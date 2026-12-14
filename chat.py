"""Tk desktop frontend. All Tk operations run on the main thread."""
from pathlib import Path
from queue import Empty, Queue
from threading import Event, Thread
import tkinter as tk
from tkinter import scrolledtext, ttk

from PIL import Image, ImageTk

import ollama_api
from conversation import run_conversation

ASSETS = Path(__file__).resolve().parent / "images"


class ChatApp:
    def __init__(self, root):
        self.root = root
        root.title("Ollama Forever Chat")
        root.configure(bg="black")
        self.events = Queue()
        self.worker = None
        self.refreshing = False
        self.stop = None
        self.closed = False
        self.models = []
        self.model_a = tk.StringVar()
        self.model_b = tk.StringVar()
        self.voice = tk.BooleanVar(value=True)
        self.status = tk.StringVar(value="Loading models...")
        self.create_main_ui()
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(50, self.poll)
        self.refresh_models()

    def create_main_ui(self):
        self.avatar = tk.Label(self.root, bg="black")
        self.avatar.pack(pady=5)
        self.images = {
            slot: self.load_image(f"model_{slot.lower()}.png")
            for slot in ("A", "B")
        }
        self.transcript = scrolledtext.ScrolledText(
            self.root, wrap=tk.WORD, bg="black", fg="lime", font=("Courier", 12),
            state="disabled",
        )
        self.transcript.pack(padx=10, pady=10, fill=tk.BOTH, expand=True)
        self.entry = tk.Entry(self.root, bg="black", fg="lime", insertbackground="lime")
        self.entry.pack(padx=10, pady=5, fill=tk.X)
        self.entry.bind("<Return>", lambda _: self.start_chat())
        controls = ttk.Frame(self.root)
        controls.pack(padx=10, pady=5, fill=tk.X)
        self.selectors = []
        for label, variable in (("Model A", self.model_a), ("Model B", self.model_b)):
            ttk.Label(controls, text=label).pack(side=tk.LEFT, padx=3)
            selector = ttk.Combobox(controls, textvariable=variable, state="readonly")
            selector.pack(side=tk.LEFT, padx=3, fill=tk.X, expand=True)
            self.selectors.append(selector)
        buttons = ttk.Frame(self.root)
        buttons.pack(padx=10, pady=5, fill=tk.X)
        self.start_button = ttk.Button(buttons, text="Start", command=self.start_chat)
        self.start_button.pack(side=tk.LEFT)
        self.stop_button = ttk.Button(buttons, text="Stop", command=self.stop_chat)
        self.stop_button.pack(side=tk.LEFT, padx=5)
        self.refresh_button = ttk.Button(buttons, text="Refresh models", command=self.refresh_models)
        self.refresh_button.pack(side=tk.LEFT)
        self.voice_check = ttk.Checkbutton(buttons, text="Speak replies", variable=self.voice)
        self.voice_check.pack(side=tk.LEFT, padx=5)
        ttk.Label(self.root, textvariable=self.status, wraplength=600).pack(pady=5)
        self.sync_controls()

    def load_image(self, name, size=(50, 50)):
        try:
            with Image.open(ASSETS / name) as image:
                return ImageTk.PhotoImage(image.resize(size, Image.Resampling.LANCZOS))
        except (OSError, ValueError):
            return None

    def show_splash_screen(self):
        # Keep the original entry point, but do not delay model discovery.
        self.root.deiconify()

    def sync_controls(self):
        busy = self.worker is not None
        self.start_button.config(state="normal" if self.models and not busy and not self.refreshing else "disabled")
        self.stop_button.config(state="normal" if busy and not self.stop.is_set() else "disabled")
        self.refresh_button.config(state="disabled" if busy or self.refreshing else "normal")
        self.voice_check.config(state="disabled" if busy else "normal")
        self.entry.config(state="disabled" if busy else "normal")
        for selector in self.selectors:
            selector.config(state="disabled" if busy or self.refreshing else "readonly")

    def refresh_models(self):
        if self.refreshing or self.worker is not None:
            return
        self.refreshing = True
        self.status.set("Discovering Ollama models...")
        self.sync_controls()

        def discover():
            try:
                self.events.put(("models", ollama_api.list_models(), None))
            except Exception as exc:
                self.events.put(("models", [], str(exc)))

        Thread(target=discover, daemon=True).start()

    def start_chat(self):
        if self.worker is not None or self.refreshing or not self.models:
            return
        seed = self.entry.get().strip()
        models = (self.model_a.get(), self.model_b.get())
        if not seed or any(model not in self.models for model in models):
            self.status.set("Select two models and enter a topic.")
            return
        self.entry.delete(0, tk.END)
        self.transcript.config(state="normal")
        self.transcript.delete("1.0", tk.END)
        self.transcript.config(state="disabled")
        self.stop = Event()
        self.worker = Thread(
            target=self.run_worker, args=(models, seed, self.stop, self.voice.get()),
            daemon=True,
        )
        self.status.set("Conversation running")
        self.sync_controls()
        self.worker.start()

    def run_worker(self, models, seed, stop, voice_enabled):
        # The engine is created, used and stopped on this worker only.
        engine = None
        error = None
        try:
            voices = []
            if voice_enabled and not stop.is_set():
                try:
                    import pyttsx3
                    engine = pyttsx3.init()
                    voices = engine.getProperty("voices") or []
                except Exception:
                    self.events.put(("notice", "Speech unavailable; continuing silently."))
            speech_failed = False

            def speak(slot, text):
                nonlocal speech_failed
                if engine is None or speech_failed:
                    return
                try:
                    if voices:
                        engine.setProperty("voice", voices[min(0 if slot == "A" else 1, len(voices)-1)].id)
                    engine.say(text)
                    engine.runAndWait()
                except Exception:
                    speech_failed = True
                    self.events.put(("notice", "Speech failed; continuing silently."))

            run_conversation(
                models, seed, stop, ollama_api.generate_response,
                lambda message: self.events.put(("message", message)),
                speak if voice_enabled else None,
            )
        except Exception as exc:
            error = str(exc)
        finally:
            if engine is not None:
                try:
                    engine.stop()
                except Exception:
                    pass
            self.events.put(("finished", error, stop.is_set()))

    def stop_chat(self):
        if self.worker is None:
            return
        self.stop.set()
        self.status.set("Stopping after the current generation or speech...")
        self.sync_controls()

    def display_message(self, message):
        self.transcript.config(state="normal")
        self.transcript.insert(tk.END, f"{message.speaker}: {message.text}\n\n")
        # Limit the visible transcript to avoid indefinite widget growth.
        if int(self.transcript.index("end-1c").split(".")[0]) > 3000:
            self.transcript.delete("1.0", "501.0")
        self.transcript.see(tk.END)
        self.transcript.config(state="disabled")
        if message.speaker.startswith("Agent "):
            image = self.images.get(message.speaker[6])
            self.avatar.config(image=image or "")

    def poll(self):
        if self.closed:
            return
        for _ in range(100):
            try:
                event = self.events.get_nowait()
            except Empty:
                break
            kind = event[0]
            if kind == "models":
                self.refreshing = False
                self.models = event[1]
                for selector, variable in zip(self.selectors, (self.model_a, self.model_b)):
                    selector.config(values=self.models)
                    if variable.get() not in self.models:
                        variable.set(self.models[0] if self.models else "")
                self.status.set(event[2] or ("Ready" if self.models else "No models installed. Pull a model and refresh."))
                self.sync_controls()
            elif kind == "message":
                self.display_message(event[1])
            elif kind == "notice":
                if not self.stop.is_set():
                    self.status.set(event[1])
            elif kind == "finished":
                # Do not admit a second worker until the first has exited.
                self.finish_worker(event[1], event[2])
        self.root.after(50, self.poll)

    def finish_worker(self, error, stopped):
        if self.closed:
            return
        if self.worker.is_alive():
            self.root.after(20, lambda: self.finish_worker(error, stopped))
            return
        self.worker = None
        self.status.set(f"Conversation failed: {error}" if error and not stopped else "Stopped" if stopped else "Finished")
        self.sync_controls()

    def close(self):
        self.closed = True
        if self.stop is not None:
            self.stop.set()
        self.root.destroy()


if __name__ == "__main__":
    from main import main
    main()
