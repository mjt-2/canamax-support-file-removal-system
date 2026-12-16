"""
Trailer Row Remover - simple window for removing trailer rows from settlement report PDFs.

Flow for the user:
  Step 1  Choose the PDF
  Step 2  Type the trailer number, press Find
  Step 3  Check the rows (all ticked by default; untick any to keep)
  Step 4  Press "Create new PDF"  -> saved next to the original, then opened so they can look
The original file is never changed.
"""
import os
import sys
import subprocess
import tkinter as tk
from tkinter import filedialog, messagebox

from remove_rows import list_rows, remove_rows, RowRemovalError

# Big, readable sizes on purpose - the people using this don't want to squint.
FONT = ("Segoe UI", 14)
FONT_BOLD = ("Segoe UI", 14, "bold")
FONT_STEP = ("Segoe UI", 16, "bold")
FONT_ROW = ("Consolas", 12)
GREEN, GREY, BLUE = "#1e7b34", "#666666", "#0b5394"


def next_free_name(path):
    """'file.pdf' -> 'file (2).pdf' if it already exists, so nothing is ever overwritten."""
    if not os.path.exists(path):
        return path
    base, ext = os.path.splitext(path)
    n = 2
    while os.path.exists(f"{base} ({n}){ext}"):
        n += 1
    return f"{base} ({n}){ext}"


def open_file(path):
    """Open the new PDF in whatever PDF viewer the computer normally uses."""
    try:
        if sys.platform.startswith("win"):
            os.startfile(path)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception:
        pass  # opening is a nice-to-have; the file is already saved


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Trailer Row Remover")
        self.geometry("1000x760")
        self.minsize(900, 650)
        self.pdf_path = None
        self.row_vars = []   # [(row_id, BooleanVar)]

        pad = {"padx": 20, "pady": (14, 4)}

        # ---- Step 1 ----
        tk.Label(self, text="Step 1:  Choose the report (PDF file)", font=FONT_STEP).pack(anchor="w", **pad)
        f1 = tk.Frame(self); f1.pack(anchor="w", padx=40)
        tk.Button(f1, text="Choose PDF file...", font=FONT_BOLD, width=18, height=1,
                  command=self.choose_file).pack(side="left")
        self.file_label = tk.Label(f1, text="No file chosen yet", font=FONT, fg=GREY)
        self.file_label.pack(side="left", padx=15)

        # ---- Step 2 ----
        tk.Label(self, text="Step 2:  Type the trailer number, then press Find", font=FONT_STEP).pack(anchor="w", **pad)
        f2 = tk.Frame(self); f2.pack(anchor="w", padx=40)
        self.trailer = tk.Entry(f2, font=("Segoe UI", 18), width=16)
        self.trailer.pack(side="left", ipady=4)
        self.trailer.bind("<Return>", lambda e: self.find())
        tk.Button(f2, text="Find", font=FONT_BOLD, width=10, command=self.find).pack(side="left", padx=15)

        # ---- Step 3 ----
        tk.Label(self, text="Step 3:  Check the rows.  Ticked rows will be REMOVED.", font=FONT_STEP).pack(anchor="w", **pad)
        tk.Label(self, text="Untick any row you want to keep.", font=FONT, fg=GREY).pack(anchor="w", padx=40)
        box = tk.Frame(self, bd=1, relief="solid"); box.pack(fill="both", expand=True, padx=40, pady=6)
        self.canvas = tk.Canvas(box, highlightthickness=0, bg="white")
        sb = tk.Scrollbar(box, orient="vertical", command=self.canvas.yview)
        self.rows_frame = tk.Frame(self.canvas, bg="white")
        self.rows_frame.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.create_window((0, 0), window=self.rows_frame, anchor="nw")
        self.canvas.configure(yscrollcommand=sb.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.show_message("Rows will appear here after you press Find.")

        # ---- Step 4 ----
        tk.Label(self, text="Step 4:  Create the new PDF", font=FONT_STEP).pack(anchor="w", **pad)
        f4 = tk.Frame(self); f4.pack(anchor="w", padx=40, pady=(0, 6))
        self.go = tk.Button(f4, text="Create new PDF", font=FONT_BOLD, width=18, bg=GREEN, fg="white",
                            activebackground=GREEN, activeforeground="white",
                            state="disabled", command=self.create)
        self.go.pack(side="left")
        tk.Button(f4, text="Start over", font=FONT, width=12, command=self.reset).pack(side="left", padx=15)
        tk.Label(self, text="Your original file is never changed. The new file is saved in the same folder.",
                 font=FONT, fg=GREY).pack(anchor="w", padx=40, pady=(0, 14))

    # ---------- helpers ----------
    def show_message(self, text, color=GREY):
        for w in self.rows_frame.winfo_children():
            w.destroy()
        tk.Label(self.rows_frame, text=text, font=FONT, fg=color, bg="white",
                 justify="left").pack(anchor="w", padx=12, pady=12)

    def update_go_button(self):
        ticked = sum(v.get() for _, v in self.row_vars)
        self.go.config(state="normal" if ticked else "disabled",
                       bg=GREEN if ticked else "#bbbbbb",
                       text=f"Create new PDF  ({ticked} row{'s' if ticked != 1 else ''})" if ticked else "Create new PDF")

    # ---------- actions ----------
    def choose_file(self):
        path = filedialog.askopenfilename(title="Choose the settlement report",
                                          filetypes=[("PDF files", "*.pdf")])
        if not path:
            return
        self.pdf_path = path
        self.file_label.config(text=os.path.basename(path), fg=BLUE)
        self.row_vars = []
        self.update_go_button()
        self.show_message("Now type the trailer number in Step 2 and press Find.")
        self.trailer.focus_set()

    def find(self):
        if not self.pdf_path:
            messagebox.showinfo("Choose a file first", "Please do Step 1 first: press \"Choose PDF file...\".")
            return
        needle = self.trailer.get().strip()
        if not needle:
            messagebox.showinfo("Type a trailer number", "Please type the trailer number in the box, then press Find.")
            return
        try:
            hits = list_rows(self.pdf_path, needle)
        except RowRemovalError as e:
            messagebox.showerror("Can't use this file", str(e))
            return
        except Exception:
            messagebox.showerror("Can't open this file",
                                 "This file couldn't be opened. Make sure it's a PDF and isn't open in another program.")
            return

        self.row_vars = []
        for w in self.rows_frame.winfo_children():
            w.destroy()
        if not hits:
            self.show_message(f"No rows found with \"{needle}\".\n\n"
                              "Check the number carefully (for example NS vs SN, 0 vs O) and press Find again.",
                              color="#b00020")
            self.update_go_button()
            return

        tk.Label(self.rows_frame, text=f"Found {len(hits)} row(s) with \"{needle}\":",
                 font=FONT_BOLD, bg="white").pack(anchor="w", padx=12, pady=(10, 4))
        for rid, page, text in hits:
            v = tk.BooleanVar(value=True)
            tk.Checkbutton(self.rows_frame, text=f"Page {page}:   {text}", variable=v, font=FONT_ROW,
                           bg="white", anchor="w", command=self.update_go_button
                           ).pack(anchor="w", padx=12, pady=3)
            self.row_vars.append((rid, v))
        self.update_go_button()

    def create(self):
        ids = [rid for rid, v in self.row_vars if v.get()]
        if not ids:
            return
        needle = self.trailer.get().strip()
        if not messagebox.askyesno("Please confirm",
                                   f"Remove {len(ids)} row(s) with \"{needle}\" and create a new PDF?\n\n"
                                   "Your original file will NOT be changed."):
            return
        base, _ = os.path.splitext(self.pdf_path)
        out = next_free_name(f"{base} - {needle} removed.pdf")
        try:
            self.config(cursor="watch"); self.update()
            remove_rows(self.pdf_path, out, ids)
        except RowRemovalError as e:
            messagebox.showerror("Nothing was saved", str(e))
            return
        except PermissionError:
            messagebox.showerror("Nothing was saved",
                                 "The new file couldn't be saved in that folder. Close any open PDFs and try again.")
            return
        except Exception as e:
            messagebox.showerror("Nothing was saved",
                                 f"Something unexpected went wrong. Please send the original file to Manjot.\n\n({e})")
            return
        finally:
            self.config(cursor="")

        messagebox.showinfo("Done!",
                            f"The new PDF is saved as:\n\n{os.path.basename(out)}\n\n"
                            "in the same folder as the original.\n\n"
                            "It will open now. Please look it over before sending it.\n\n"
                            "Reminder: totals and summaries are NOT changed.")
        open_file(out)
        self.reset(keep_file=True)

    def reset(self, keep_file=False):
        if not keep_file:
            self.pdf_path = None
            self.file_label.config(text="No file chosen yet", fg=GREY)
        self.trailer.delete(0, "end")
        self.row_vars = []
        self.update_go_button()
        self.show_message("Rows will appear here after you press Find.")


if __name__ == "__main__":
    App().mainloop()
