import math
import subprocess as proc
from typing import List, Optional
import urllib.request
import json
import time
import os
from dotenv import load_dotenv


BLOCK_SIZE : int = 512
RETRY_LIMIT_TIMEOUT : int = 6
FIELDS = {
    "name":     (0,   100),  #filename of the data's content
    "mode":     (100, 8),
    "uid":      (108, 8),
    "gid":      (116, 8),   
    "size":     (124, 12),   #octal string
    "mtime":    (136, 12),
    "chksum":   (148, 8),
    "typeflag": (156, 1),   #type of header(x/g/0/etc...)
    "linkname": (157, 100),
    "magic":    (257, 6),
    "uname":    (265, 32),
    "gname":    (297, 32),
    "prefix":   (345, 131),
}


def fetch_range(url: str, start: int, length: int = 512, retries: int = RETRY_LIMIT_TIMEOUT) -> bytes:
    end = start + length - 1
    last_exc = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url)
            req.add_header("Range", f"bytes={start}-{end}")
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.read()
        except Exception as e:
            last_exc = e
            wait = 2 ** attempt  #try in 1,2,4,8,16 seconds
            print(f"[retry {attempt+1}/{retries}] fetch failed at byte {start}: {e}, waiting {wait}s")
            time.sleep(wait)
    raise RuntimeError(f"fetch_range failed after {retries} retries at byte {start}") from last_exc


def runproc(commands : List[str]) -> proc.CompletedProcess:
    process = proc.run(commands, shell=True, capture_output=True, text=True)
    return process


def parse_header(block: bytes) -> dict:
    header = {}
    for name, (off, size) in FIELDS.items():
        raw = block[off : off + size]
        header[name] = raw.rstrip(b"\x00").decode("utf-8", errors="replace")
    return header

#octal-string to dec converter
def parse_size(octal_str: str) -> int:
    s = octal_str.strip()
    return int(s, 8) if s else 0

#size occupied by the data blocks (in 512 byte multiples)
def data_blocks(size: int) -> int:
    return math.ceil(size / BLOCK_SIZE) if size > 0 else 0

def is_zero_block(block: bytes) -> bool:
    return not any(block)

def write_index_to_json(index: dict[str, tuple[int, int]], path: str):
    with open(path, "w") as f:
        json.dump(index, f)

def map_typeflag_counts(headers_type_counter: dict[str, int]) -> dict[str, int]:
    mapping = {
        "regular file": ("0", "\0", "7"),
        "hard link": ("1",),
        "symbolic link": ("2",),
        "character device": ("3",),
        "block device": ("4",),
        "directory": ("5",),
        "fifo": ("6",),
        "pax header": ("x", "g"),
        "long name": ("L",),
        "long link": ("K",),
    }
    result: dict[str, int] = {}
    for label, flags in mapping.items():
        result[label] = sum(headers_type_counter.get(f, 0) for f in flags)
    return result


def build_index(url: str) -> dict[str, tuple[int, int]]:
    """
    Iterate tar via HTTP range requests and return { filename -> (byte_start, byte_end) }
    where byte_start/end are the inclusive byte offsets of the file's data inside the tar.
    """
    index: dict[str, tuple[int, int]] = {}
    ptr = 0
    # GNU @LongLink stash (metadata for not this but next file block)
    pending_long_name: Optional[str] = None
    zero_blocks_seen = 0
    headers_type_counter = {}

    while True:
        block = fetch_range(url, ptr, BLOCK_SIZE)
        #>=2 zero-blocks or EOF should break loop (i hope)
        if is_zero_block(block):
            zero_blocks_seen += 1
            ptr += BLOCK_SIZE
            if zero_blocks_seen >= 2:
                break
            continue
        zero_blocks_seen = 0 
        
        #header parsing shit
        header = parse_header(block)
        typeflag = header["typeflag"] or "0"
        size = parse_size(header["size"])
        #how much data blocks the data takkes up (in 512 byte multiples)
        n_data_blocks = data_blocks(size)
        #pending name can be passed over from last iteration if a typeflag=L 
        name = pending_long_name or (
                header["prefix"].rstrip("/") + "/" + header["name"] if header["prefix"] 
                else header["name"]
        )
        pending_long_name = None

        print(f"\n[byte: {ptr}] name: {name}\nsize: {size}\ntypeflag: {typeflag}\n")

        headers_type_counter[typeflag] = headers_type_counter.get(typeflag, 0) + 1

        #actual file in this block (index or do whatever operation we gotta)
        if typeflag in ("0", "\0", "7"):
            data_start = ptr + BLOCK_SIZE
            data_end   = data_start + size - 1
            index[name] = (data_start, data_end)
            reg_files_count = (
                    (headers_type_counter.get("0") or 0) +
                    (headers_type_counter.get("\0") or 0) +
                    (headers_type_counter.get("7") or 0)
            )
            print(f"regular file, start: {data_start} | end: {data_end}, FOUND: {reg_files_count}\n")
            ptr = data_start + (n_data_blocks * BLOCK_SIZE)

       #link/directory/char dev/blk dev/etc (not actual file)
        elif typeflag in ("1", "2", "3", "4", "5", "6"):
            ptr += BLOCK_SIZE 

        #if header size >100 bytes, special link where file is in different block, not here
        elif typeflag == "L":
             raw_name = fetch_range(url, ptr + BLOCK_SIZE, n_data_blocks * BLOCK_SIZE)
             pending_long_name = raw_name.rstrip(b"\x00").decode("utf-8", errors="replace")
             ptr += BLOCK_SIZE + (n_data_blocks * BLOCK_SIZE)
            
        # x,g=pax headers, K=symlink, can skip
        elif typeflag in ("K", "x", "X", "g"):
            ptr += BLOCK_SIZE + (n_data_blocks * BLOCK_SIZE)
        else:
            print(f"[warn] unknown typeflag {typeflag!r} for {name!r}, skipping")
            ptr += BLOCK_SIZE + (n_data_blocks * BLOCK_SIZE)

    print("Headers encountered list:")
    print(json.dumps(map_typeflag_counts(headers_type_counter), indent=2))
    return index


start = time.perf_counter()
load_dotenv()

url= os.getenv("TAR_FILE") or ""
indexPath = os.getenv("INDEX_FILE") or "./index.json"

indexes = build_index(url)
write_index_to_json(indexes, indexPath)

elapsed = time.perf_counter() - start
print(f"{elapsed:.2f}s")
