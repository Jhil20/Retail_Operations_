"""In-store Hub Simulator (Module 6).

Plays the role of the Brightleaf store hub:
1. Replays synthetic files into live outbox/ over time with speed setting.
2. Polls inbox/ for change files, validates against spec rules, updates price list, and writes ACK or REJ.
3. On request: re-emits a sent file (idempotency demo) or emits a damaged file (quarantine demo).
4. Maintains an independent log of all emitted and processed files.
"""

import os
import sys
import time
import shutil
import logging
import argparse
import xml.etree.ElementTree as ET
from pathlib import Path
from decimal import Decimal
from datetime import datetime
from typing import Dict, Any, List, Optional

# Logging setup
LOG_PATH = Path("data/simulator.log")
LOG_PATH.parent.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [HUB-SIMULATOR] %(levelname)s: %(message)s",
    handlers=[
        logging.FileHandler(str(LOG_PATH), encoding="utf-8"),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger("HubSimulator")

# Spec Error codes
E301 = ("E301", "Store ID does not match hub.")
E302 = ("E302", "File is not well-formed XML.")
E312 = ("E312", "Variant is required. Send 000 for the base item.")
E315 = ("E315", "Description longer than 24 characters.")
E318 = ("E318", "Price must be greater than 0.00 and at most 999.99, exactly 2 decimal places.")
E320 = ("E320", "Department does not exist on the hub.")
E321 = ("E321", "Tax group does not exist on the hub.")
E330 = ("E330", "Item does not exist for update or deactivate.")
E331 = ("E331", "Item already exists for add.")
E410 = ("E410", "Account maintenance is not accepted. Create and edit business accounts at the hub terminal.")

class HubSimulator:
    def __init__(
        self,
        source_dir: Path = Path("Requirements/data_package/outbox"),
        outbox_dir: Path = Path("data/outbox"),
        inbox_dir: Path = Path("data/inbox"),
        speed_seconds_per_day: float = 60.0,
        store_id: str = "BL01"
    ):
        self.source_dir = source_dir
        self.outbox_dir = outbox_dir
        self.inbox_dir = inbox_dir
        self.processed_dir = inbox_dir / "processed"
        self.speed = speed_seconds_per_day
        self.store_id = store_id

        self.outbox_dir.mkdir(parents=True, exist_ok=True)
        self.inbox_dir.mkdir(parents=True, exist_ok=True)
        self.processed_dir.mkdir(parents=True, exist_ok=True)

        # Internal state of items, depts, tax groups
        self.pricelists: Dict[str, Dict[str, Any]] = {}
        self.departments: Dict[str, str] = {
            "10": "Coffee & Espresso", "11": "Tea & Cold Drinks", "12": "Bakery",
            "13": "Sandwiches & Prepared", "20": "Snacks & Candy", "21": "Grocery",
            "22": "Dairy & Eggs", "23": "Fresh Produce", "30": "Beer & Wine",
            "40": "Household", "41": "Health & Beauty", "50": "Bags & Fees",
            "51": "Bottle Deposit", "99": "Open Department"
        }
        self.tax_groups: Dict[str, str] = {"T0": "Exempt", "T1": "General", "T2": "Prepared"}
        self.applied_change_ids: set = set()
        self.emitted_files: List[str] = []

        self._load_initial_pricelists()

    def _load_initial_pricelists(self):
        """Loads baseline pricelists from source."""
        for pl in self.source_dir.glob("PRICELIST_*.xml"):
            try:
                root = ET.parse(pl).getroot()
                s_id = root.attrib.get("storeId", "BL01")
                if s_id not in self.pricelists:
                    self.pricelists[s_id] = {}
                for it in root.findall(".//Item"):
                    code = it.attrib.get("code")
                    var = it.attrib.get("variant", "000")
                    self.pricelists[s_id][(code, var)] = dict(it.attrib)
            except Exception as e:
                logger.error(f"Failed to load pricelist {pl.name}: {e}")

    def emit_file(self, src_file: Path) -> Path:
        """Copies a file into live outbox, preserving mtime."""
        dest = self.outbox_dir / src_file.name
        shutil.copy2(src_file, dest)
        self.emitted_files.append(dest.name)
        logger.info(f"EMITTED: {dest.name} -> {self.outbox_dir}")
        return dest

    def re_emit_file(self, filename: str) -> Optional[Path]:
        """Re-emits a previously sent file to test platform idempotency."""
        src = self.source_dir / filename
        if not src.exists():
            logger.warning(f"Source file {filename} does not exist in {self.source_dir}")
            return None
        dest = self.emit_file(src)
        logger.info(f"RE-EMITTED (Idempotency Test): {filename}")
        return dest

    def emit_damaged_file(self, filename: str = "TLOG_BL01_999999_DAMAGED.xml") -> Path:
        """Emits an intentionally corrupted file to test platform quarantine handling."""
        dest = self.outbox_dir / filename
        with open(dest, "w", encoding="utf-8") as f:
            f.write("""<?xml version="1.0" encoding="UTF-8"?>
<TransactionLog formatVersion="2.1" storeId="BL01" businessDate="2026-10-15" batchSeq="999">
  <Transaction seq="999001" type="SALE" status="COMPLETED" device="R1" staff="201">
    <ItemLine line="1" itemCode="200000001018" desc="Corrupt Item" dept="10" qty="1" unitPrice="2.45" amount="2.45" taxGr
""")
        self.emitted_files.append(filename)
        logger.warning(f"EMITTED DAMAGED FILE (Quarantine Test): {filename}")
        return dest

    def process_change_files_in_inbox(self) -> List[Path]:
        """
        Polls inbox/ for change files.
        Ignores files ending in .tmp.
        Validates against hub rules, applies items, moves to processed/, writes ACK or REJ.
        """
        processed_responses = []
        for f in self.inbox_dir.iterdir():
            if not f.is_file() or f.name.endswith(".tmp") or f.name.startswith("."):
                continue

            logger.info(f"PICKED UP CHANGE FILE: {f.name}")
            resp_path = self._process_single_change_file(f)
            if resp_path:
                processed_responses.append(resp_path)

        return processed_responses

    def _process_single_change_file(self, file_path: Path) -> Optional[Path]:
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # Check well-formed XML
        try:
            root = ET.parse(file_path).getroot()
        except Exception:
            change_id = file_path.stem
            return self._write_reject(change_id, self.store_id, now_str, E302, file_path)

        change_id = root.attrib.get("changeId", file_path.stem)
        store_id = root.attrib.get("storeId", "")

        # Check account / unauthorized maintenance
        if "account" in file_path.name.lower() or root.find(".//Account") is not None:
            return self._write_reject(change_id, store_id, now_str, E410, file_path)

        # Check storeId
        if store_id and store_id != self.store_id:
            return self._write_reject(change_id, store_id, now_str, E301, file_path)

        # Check duplicate changeId
        if change_id in self.applied_change_ids:
            return self._write_ack(change_id, store_id, now_str, "ALREADY_APPLIED", [], file_path)

        # Validate items
        items_el = root.find("Items")
        if items_el is None:
            return self._write_reject(change_id, store_id, now_str, E302, file_path)

        store_items = self.pricelists.get(store_id, {})
        item_results = []
        has_rejected = False
        has_applied = False

        for it in items_el.findall("Item"):
            action = it.attrib.get("action", "update").lower()
            code = it.attrib.get("code")
            variant = it.attrib.get("variant")
            desc = it.attrib.get("description", "")
            price_str = it.attrib.get("price")
            dept = it.attrib.get("dept")
            tax_group = it.attrib.get("taxGroup")

            # Check rule E312: variant required
            if not variant:
                item_results.append((code, "", action, "REJECTED", E312[0], E312[1]))
                has_rejected = True
                continue

            # Check rule E315: description <= 24
            if desc and len(desc) > 24:
                item_results.append((code, variant, action, "REJECTED", E315[0], E315[1]))
                has_rejected = True
                continue

            # Check rule E318: price validity
            if price_str is not None:
                try:
                    price_dec = Decimal(price_str)
                    if price_dec <= Decimal("0.00") or price_dec > Decimal("999.99"):
                        item_results.append((code, variant, action, "REJECTED", E318[0], E318[1]))
                        has_rejected = True
                        continue
                except Exception:
                    item_results.append((code, variant, action, "REJECTED", E318[0], E318[1]))
                    has_rejected = True
                    continue

            # Check rule E320: dept
            if dept and dept not in self.departments:
                item_results.append((code, variant, action, "REJECTED", E320[0], E320[1]))
                has_rejected = True
                continue

            # Check rule E321: taxGroup
            if tax_group and tax_group not in self.tax_groups:
                item_results.append((code, variant, action, "REJECTED", E321[0], E321[1]))
                has_rejected = True
                continue

            key = (code, variant)

            # Check rule E330 / E331
            if action == "add":
                if key in store_items:
                    item_results.append((code, variant, action, "REJECTED", E331[0], E331[1]))
                    has_rejected = True
                    continue
                # Apply add
                store_items[key] = dict(it.attrib)
                item_results.append((code, variant, action, "APPLIED", None, None))
                has_applied = True

            elif action == "update":
                if key not in store_items:
                    item_results.append((code, variant, action, "REJECTED", E330[0], E330[1]))
                    has_rejected = True
                    continue
                # Apply update
                store_items[key].update(dict(it.attrib))
                item_results.append((code, variant, action, "APPLIED", None, None))
                has_applied = True

            elif action == "deactivate":
                if key not in store_items:
                    item_results.append((code, variant, action, "REJECTED", E330[0], E330[1]))
                    has_rejected = True
                    continue
                store_items[key]["active"] = "N"
                item_results.append((code, variant, action, "APPLIED", None, None))
                has_applied = True

        overall_result = "APPLIED"
        if has_rejected and has_applied:
            overall_result = "PARTIAL"
        elif has_rejected and not has_applied:
            overall_result = "REJECTED"

        self.applied_change_ids.add(change_id)
        return self._write_ack(change_id, store_id, now_str, overall_result, item_results, file_path)

    def _write_ack(self, change_id: str, store_id: str, now_str: str, result: str, item_results: list, file_path: Path) -> Path:
        ack_file_name = f"ACK_{store_id}_{change_id}.xml"
        ack_path = self.outbox_dir / ack_file_name

        root = ET.Element("ChangeAck", {
            "changeId": change_id,
            "storeId": store_id,
            "processed": now_str,
            "result": result
        })
        for it in item_results:
            attrs = {"code": str(it[0]), "variant": str(it[1]), "action": it[2], "result": it[3]}
            if it[4]: attrs["errorCode"] = it[4]
            if it[5]: attrs["message"] = it[5]
            ET.SubElement(root, "ItemResult", attrs)

        xml_str = '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="utf-8").decode("utf-8")
        with open(ack_path, "w", encoding="utf-8") as f:
            f.write(xml_str)

        # Move processed change file to inbox/processed/
        dest_processed = self.processed_dir / file_path.name
        shutil.move(str(file_path), str(dest_processed))
        logger.info(f"PROCESSED CHANGE FILE -> {ack_file_name} (Result: {result})")
        return ack_path

    def _write_reject(self, change_id: str, store_id: str, now_str: str, err: tuple, file_path: Path) -> Path:
        rej_file_name = f"REJ_{store_id}_{change_id}.xml"
        rej_path = self.outbox_dir / rej_file_name

        root = ET.Element("ChangeReject", {
            "changeId": change_id,
            "storeId": store_id,
            "processed": now_str,
            "errorCode": err[0],
            "message": err[1]
        })
        xml_str = '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="utf-8").decode("utf-8")
        with open(rej_path, "w", encoding="utf-8") as f:
            f.write(xml_str)

        dest_processed = self.processed_dir / file_path.name
        shutil.move(str(file_path), str(dest_processed))
        logger.warning(f"REJECTED CHANGE FILE -> {rej_file_name} ({err[0]}: {err[1]})")
        return rej_path

    def replay_all_files(self, delay_seconds: float = 0.0):
        """Replays all provided files into live outbox in chronological order."""
        files = [f for f in self.source_dir.iterdir() if f.is_file() and not f.name.endswith(".tmp")]
        # Sort by mtime
        files.sort(key=lambda f: f.stat().st_mtime)

        logger.info(f"Starting replay of {len(files)} files into {self.outbox_dir}...")
        for idx, f in enumerate(files, start=1):
            self.emit_file(f)
            self.process_change_files_in_inbox()
            if delay_seconds > 0:
                time.sleep(delay_seconds)

        logger.info("Replay completed.")

def main():
    parser = argparse.ArgumentParser(description="Brightleaf Hub Simulator")
    parser.add_argument("--source", default="Requirements/data_package/outbox", help="Static source files")
    parser.add_argument("--outbox", default="data/outbox", help="Live outbox folder")
    parser.add_argument("--inbox", default="data/inbox", help="Live inbox folder")
    parser.add_argument("--speed", type=float, default=60.0, help="Seconds per business day")
    parser.add_argument("--mode", default="replay", choices=["replay", "loop", "re-emit", "damaged"], help="Mode")
    parser.add_argument("--file", default="", help="File to re-emit")

    args = parser.parse_args()

    sim = HubSimulator(
        source_dir=Path(args.source),
        outbox_dir=Path(args.outbox),
        inbox_dir=Path(args.inbox),
        speed_seconds_per_day=args.speed
    )

    if args.mode == "replay":
        sim.replay_all_files(delay_seconds=0.0)
    elif args.mode == "re-emit":
        if args.file:
            sim.re_emit_file(args.file)
        else:
            sim.re_emit_file("TLOG_BL01_000001.xml")
    elif args.mode == "damaged":
        sim.emit_damaged_file()
    elif args.mode == "loop":
        logger.info("Entering continuous loop monitoring inbox and emitting updates...")
        while True:
            sim.process_change_files_in_inbox()
            time.sleep(5)

if __name__ == "__main__":
    main()
