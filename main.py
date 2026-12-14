from tkinter import Tk
from chat import ChatApp


def main():
    root = Tk()
    ChatApp(root).show_splash_screen()
    root.mainloop()


if __name__ == "__main__":
    main()
