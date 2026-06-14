

# extended tar utility to extract over http(s)

> reference for tar header format: [GNU tar docs](https://www.gnu.org/software/tar/manual/html_node/Standard.html)


#### usage:

set the .env.example:
```conf
#tar file path exposed over http (ex - https://somefile.tar) 
TAR_FILE=
#output file json file (ex - index.json) i.e: [start, end] byte range for files in that tar file extracted
INDEX_FILE=
```

install dependencies
```bash
uv install
uv sync
```

run:
```bash
uv run main.py
```

---
