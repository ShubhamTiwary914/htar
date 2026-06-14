import os
import json
import subprocess


def extract_and_check(index_path: str):
    with open(index_path, "r") as f:
        index = json.load(f)
    valids=0; invalids=0;

    for filename, (start, end) in index.items():
        path = f"./data/{filename}"
        cmd = [ "curl", "-s", "-r", f"{start}-{end}", URL, "-o", path  ]

        print(f"checking for {path}")
        subprocess.run(cmd)

        result = subprocess.run(["file", path], capture_output=True, text=True)
        print(result.stdout.strip())
        if "PDF" in result.stdout:
            valids += 1
            print(f"{path} valid")
        else:
            invalids += 1
            print(f"{path} is invalid")
        print("\n")
    print(f"\nPASS: {valids}\nFAILS: {invalids}")

URL = os.getenv("TAR_FILE") 
extract_and_check("INDEX_FILE")
