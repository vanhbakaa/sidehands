"""An app with bad manners, for test_background.py: a splash screen first, the real window later, and it keeps asking for the
focus. With "single" as argument only one copy runs: the next one hands over and leaves, like a chat app in the tray."""
import socket
import sys
import tkinter as tk
from tkinter import messagebox

lock = socket.socket()
if "single" in sys.argv:
    try:
        lock.bind(("127.0.0.1", 47989))
    except OSError:
        sys.exit()

root = tk.Tk()
root.withdraw()
splash = tk.Toplevel(root)
splash.title("Pushy splash")
splash.geometry("300x120+200+200")
tk.Label(splash, text="Loading").pack(pady=40)
splash.focus_force()


def ready():
    splash.destroy()
    root.title("Pushy")
    root.geometry("520x320+240+240")
    field = tk.Entry(root, width=50)
    field.pack(pady=20)
    tk.Button(root, text="Ask", width=20, height=3, command=lambda: root.title(f"Pushy {messagebox.askyesno('Sure?', 'Really?')}")).pack()
    root.deiconify()
    root.lift()
    root.focus_force()
    field.focus_force()


root.after(1500, ready)
root.mainloop()
