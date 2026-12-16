# Canamax Support File Removal System

Small Windows tool that takes a driver settlement report PDF and removes the rows for a trailer number. Everything else on the page stays exactly the same: same fonts, same spacing, same page numbers. The box just closes up where the rows were.

It works by editing the PDF's own drawing instructions. It deletes the lines that draw those rows and moves everything below them up. Nothing gets redrawn, so nothing changes look. Before saving, it checks the new file against the original and refuses to save if anything other than the removed rows is different.

## Using it

Run `Trailer Row Remover.exe`, pick the PDF, type the trailer number, untick any rows you want to keep, and hit **Create new PDF**. The new file is saved next to the original. The original is never touched.

Reports have to be printed from Crystal Reports with **Microsoft Print to PDF**. Other PDF makers lay the page out differently, and the tool will refuse those files.

## Building the .exe

On Windows with Python installed, double-click `build.bat`. The program ends up in `dist\`. Copy that one file to whoever needs it.

To run it without building:

```
pip install -r requirements.txt
python trailer_remover.py
```

There's also a command line version:

```
python remove_rows.py list report.pdf NS173105
python remove_rows.py remove report.pdf out.pdf 1-11 1-12 1-13
```

## Things to know

- Totals and summaries aren't recalculated. They still include the removed rows.
- Only tested on Canamex driver settlement reports so far.
- Don't commit real reports to this repo. `.gitignore` already blocks PDFs.
