# Social to MD

This is a small script that converts your LinkedIn posts to Markdown so you can publish them somewhere else. I developed it to publish some of my posts on my personal website.

## Prerequisites

1. Request your data manually here.
2. When you get an e-mail to notify you that it's ready, download the archive and extract its content.
3. Put the file named `Shares.csv` into a folder called `data/` in this project folder. It should have the following columns: `Date, ShareLink, ShareCommentary, SharedUrl, MediaUrl, Visibility`

## Run the script

I recommend to use uv but any Python environment will do:

```bash
uv run convert_shares.py
```
