import html
import json
import re
import sys
import threading
from pathlib import Path
import customtkinter as ctk
from hw_scores import score_cpu, score_gpu, evaluate_game
from steam_sync import (
    init_steam_db, needs_monthly_game_sync, get_last_sync_str,
    sync_top_100_steam, load_cached_games
)

DEFAULT_EXPORT = Path("exported_build.json")
FILTERS = ["All", "Recommended", "Minimum", "Below Min"]


class GameCheckerApp(ctk.CTk):
    def __init__(self, build_path: Path | None = None):
        super().__init__()
        self.title("Steam Top 100 Game Checker")
        self.geometry("1180x780")
        ctk.set_appearance_mode("dark")

        init_steam_db()
        self.games = []
        self.build_data = self._load_build_file(build_path)

        self._build_ui()
        self.load_and_render()

        if needs_monthly_game_sync():
            self.run_sync_async()

    def _load_build_file(self, path: Path | None) -> dict:
        target = path if (path and path.exists()) else (DEFAULT_EXPORT if DEFAULT_EXPORT.exists() else None)
        if target:
            try:
                return json.loads(target.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {"build_name": "Manual Input", "cpu": "", "gpu": "", "ram_gb": 16}

    def _build_ui(self):
        # Top bar: Build hardware inputs
        top = ctk.CTkFrame(self)
        top.pack(fill="x", padx=12, pady=(10, 6))

        ctk.CTkLabel(top, text="CPU:").pack(side="left", padx=(10, 4))
        self.cpu_entry = ctk.CTkEntry(top, width=210, placeholder_text="e.g. Ryzen 5 7500X3D")
        self.cpu_entry.pack(side="left", padx=(0, 10), pady=8)
        self.cpu_entry.insert(0, self.build_data.get("cpu", ""))

        ctk.CTkLabel(top, text="GPU:").pack(side="left", padx=(0, 4))
        self.gpu_entry = ctk.CTkEntry(top, width=210, placeholder_text="e.g. RX 9060 XT")
        self.gpu_entry.pack(side="left", padx=(0, 10))
        self.gpu_entry.insert(0, self.build_data.get("gpu", ""))

        ctk.CTkLabel(top, text="RAM (GB):").pack(side="left", padx=(0, 4))
        self.ram_entry = ctk.CTkEntry(top, width=60, placeholder_text="16")
        self.ram_entry.pack(side="left", padx=(0, 10))
        self.ram_entry.insert(0, str(self.build_data.get("ram_gb", 16)))

        ctk.CTkButton(top, text="Check Build", width=105, command=self.render_games).pack(side="left", padx=4)

        self.sync_btn = ctk.CTkButton(top, text="Sync Top 100", width=115, command=self.run_sync_async)
        self.sync_btn.pack(side="right", padx=10)

        self.status_lbl = ctk.CTkLabel(top, text=get_last_sync_str(), anchor="e")
        self.status_lbl.pack(side="right", padx=8)

        # Filter & Summary bar
        fbar = ctk.CTkFrame(self, fg_color="transparent")
        fbar.pack(fill="x", padx=12, pady=(2, 6))

        self.search_var = ctk.StringVar()
        self.search_var.trace_add("write", lambda *_: self.render_games())
        ctk.CTkEntry(fbar, textvariable=self.search_var, width=260, placeholder_text="Search games...").pack(side="left", padx=(0, 10))

        self.filter_var = ctk.StringVar(value="All")
        ctk.CTkSegmentedButton(
            fbar, values=FILTERS, variable=self.filter_var, command=lambda _v: self.render_games()
        ).pack(side="left")

        self.summary_lbl = ctk.CTkLabel(fbar, text="", font=("", 13, "bold"))
        self.summary_lbl.pack(side="right", padx=6)

        # Games table
        self.table = ctk.CTkScrollableFrame(self)
        self.table.pack(fill="both", expand=True, padx=12, pady=(0, 12))

    def run_sync_async(self):
        self.sync_btn.configure(state="disabled")
        def worker():
            sync_top_100_steam(lambda msg: self.after(0, lambda: self.status_lbl.configure(text=msg)))
            self.after(0, self.load_and_render)
            self.after(0, lambda: self.sync_btn.configure(state="normal"))
        threading.Thread(target=worker, daemon=True).start()

    def load_and_render(self):
        self.games = load_cached_games()
        self.render_games()

    def _get_current_build_scores(self) -> dict:
        cpu_txt = self.cpu_entry.get().strip()
        gpu_txt = self.gpu_entry.get().strip()
        try:
            ram_gb = int(float(self.ram_entry.get().strip() or 16))
        except ValueError:
            ram_gb = 16
        return {
            "cpu_score": score_cpu(cpu_txt) or 0,
            "gpu_score": score_gpu(gpu_txt) or 0,
            "ram_gb": ram_gb,
        }

    def render_games(self):
        for w in self.table.winfo_children():
            w.destroy()

        if not self.games:
            ctk.CTkLabel(self.table, text="No Steam games cached yet. Click 'Sync Top 100' above.").pack(pady=30)
            return

        build = self._get_current_build_scores()
        query = self.search_var.get().strip().lower()
        filt = self.filter_var.get()

        headers = ["#", "Game", "Status", "Rough 1080p FPS", "Notes", ""]
        for col, text in enumerate(headers):
            ctk.CTkLabel(self.table, text=text, font=("", 13, "bold")).grid(row=0, column=col, padx=8, pady=6, sticky="w")

        counts = {"Recommended": 0, "Minimum": 0, "Below Min": 0, "Unknown": 0}
        row_idx = 1

        for g in self.games:
            res = evaluate_game(build, g["min_req"], g["rec_req"])
            counts[res["status"]] = counts.get(res["status"], 0) + 1

            if query and query not in g["name"].lower():
                continue
            if filt != "All" and res["status"] != filt:
                continue

            color = {
                "Recommended": "#4ade80",
                "Minimum": "#facc15",
                "Below Min": "#f87171",
                "Unknown": "#9ca3af",
            }.get(res["status"], "#ffffff")

            ctk.CTkLabel(self.table, text=str(g["rank"]), width=35, anchor="w").grid(row=row_idx, column=0, padx=8, pady=4, sticky="w")
            ctk.CTkLabel(self.table, text=g["name"][:46], width=330, anchor="w").grid(row=row_idx, column=1, padx=8, pady=4, sticky="w")
            ctk.CTkLabel(self.table, text=res["status"], text_color=color, width=110, anchor="w", font=("", 13, "bold")).grid(row=row_idx, column=2, padx=8, pady=4, sticky="w")
            ctk.CTkLabel(self.table, text=res["fps"], width=125, anchor="w").grid(row=row_idx, column=3, padx=8, pady=4, sticky="w")
            ctk.CTkLabel(self.table, text=res["note"][:38], width=250, anchor="w").grid(row=row_idx, column=4, padx=8, pady=4, sticky="w")
            ctk.CTkButton(
                self.table, text="Specs", width=65, fg_color="#3b3b3b",
                command=lambda game=g: self.show_raw_specs(game)
            ).grid(row=row_idx, column=5, padx=6, pady=4)
            row_idx += 1

        score_info = f"CPU Score: {build['cpu_score']} | GPU Score: {build['gpu_score']}"
        self.summary_lbl.configure(
            text=f"{score_info}   —   Rec: {counts['Recommended']}  |  Min: {counts['Minimum']}  |  Below: {counts['Below Min']}"
        )

    def show_raw_specs(self, game: dict):
        win = ctk.CTkToplevel(self)
        win.title(f"Steam Specs: {game['name']}")
        win.geometry("580x460")

        def clean(raw: str) -> str:
            if not raw:
                return "Not listed."
            t = re.sub(r"<br\s*/?>", "\n", raw, flags=re.I)
            t = re.sub(r"</?(li|p|div|strong|b)[^>]*>", "\n", t, flags=re.I)
            t = html.unescape(re.sub(r"<[^>]+>", " ", t))
            return "\n".join(line.strip() for line in t.splitlines() if line.strip())

        box = ctk.CTkTextbox(win)
        box.pack(fill="both", expand=True, padx=12, pady=12)
        box.insert("1.0", f"=== {game['name']} ===\n\n--- MINIMUM ---\n{clean(game['raw_min'])}\n\n--- RECOMMENDED ---\n{clean(game['raw_rec'])}")
        box.configure(state="disabled")


if __name__ == "__main__":
    arg_path = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    GameCheckerApp(arg_path).mainloop()
