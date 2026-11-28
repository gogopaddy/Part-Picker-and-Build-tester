import csv
import json
import random
import re
import subprocess
import sys
import threading
import webbrowser
from datetime import datetime
from pathlib import Path
from tkinter import filedialog
import customtkinter as ctk
from db_sync import (
    init_db, backup_db, needs_monthly_update, sync_opendb, search_parts,
    add_custom_part, list_builds, list_builds_detailed, save_build, load_build,
    delete_build, add_inventory_item, list_inventory, set_inventory_in_use,
    delete_inventory_item
)
from compat import check_compatibility, is_part_compatible

DEFAULT_CATEGORIES = ["CPU", "Motherboard", "RAM", "GPU", "Storage", "Case", "PSU", "Cooler"]
EXTRA_CATEGORIES = ["Storage", "RAM", "GPU", "Cooler", "Case Fan", "Thermal Paste / Misc"]
ALL_CATEGORIES = list(dict.fromkeys(DEFAULT_CATEGORIES + EXTRA_CATEGORIES))
CONDITIONS = ["New", "Used", "Refurbished", "Owned (£0)"]
BUILD_STATUSES = ["Planning", "Sourcing", "Built", "Sold"]

PREFS_PATH = Path("preferences.json")

DEFAULT_PREFS = {
    "appearance": "Dark",
    "color_combo": "Midnight Blue",
    "scaling": "100%",
    "currency": "£",
    "default_condition": "Used",
    "compat_only_default": True,
}

COLOR_COMBOS = {
    "Midnight Blue":      {"bg": ("#eef2f9", "#1a1c23"), "frame": ("#e1e8f5", "#242834"), "accent": "#2b59c3", "hover": "#3a6fe0"},
    "Emerald Matrix":     {"bg": ("#edf7f2", "#111a16"), "frame": ("#ddf0e6", "#192822"), "accent": "#1f7a4c", "hover": "#299e63"},
    "Cyberpunk Magenta":  {"bg": ("#f9eef5", "#1a1221"), "frame": ("#f2dfeb", "#281b33"), "accent": "#b8257a", "hover": "#d93694"},
    "Sunset Amber":       {"bg": ("#faf3ec", "#1f1814"), "frame": ("#f3e6d8", "#2e231d"), "accent": "#c96a1b", "hover": "#e37e29"},
    "Crimson Carbon":     {"bg": ("#f9eff1", "#181416"), "frame": ("#f2e0e4", "#261e21"), "accent": "#a62639", "hover": "#c7344a"},
    "Nordic Frost":       {"bg": ("#eef4f8", "#1b2028"), "frame": ("#e0ebf2", "#262d38"), "accent": "#4c7ea3", "hover": "#5f96bf"},
    "Synthwave Purple":   {"bg": ("#f2effa", "#161326"), "frame": ("#e6e0f5", "#231e3b"), "accent": "#6f42c1", "hover": "#8658db"},
    "Forest Moss":        {"bg": ("#f1f6ee", "#161c15"), "frame": ("#e4ede0", "#222b20"), "accent": "#4f772d", "hover": "#64963a"},
    "Ocean Teal":         {"bg": ("#edf6f7", "#111c1e"), "frame": ("#ddeef0", "#1a2b2e"), "accent": "#1b7f8c", "hover": "#259eae"},
    "Slate Gold":         {"bg": ("#f7f5ee", "#1c1c1e"), "frame": ("#ede9dc", "#29292d"), "accent": "#b08926", "hover": "#cca133"},
}



class PCPickerApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Offline PC Part Picker")
        self.geometry("1320x820")
        ctk.set_appearance_mode("dark")

        init_db()
        self.prefs = self._load_prefs()
        self.rows = []
        self.current_build_name = None

        ctk.set_appearance_mode(self.prefs["appearance"].lower())
        self._apply_scaling(self.prefs["scaling"])
        self._build_ui()
        self.apply_color_combo(self.prefs["color_combo"])
        self.reset_to_default_rows()
        self.refresh_builds_dropdown()
        self.refresh_inventory_tab()
        self.refresh_ledger_tab()

        if needs_monthly_update():
            self.run_sync_async()

    def _build_ui(self):
        # Global top status & utility bar
        util = ctk.CTkFrame(self)
        util.pack(fill="x", padx=12, pady=(10, 4))

        self.status_lbl = ctk.CTkLabel(util, text="Database ready", anchor="w")
        self.status_lbl.pack(side="left", padx=10)

        self.sync_btn = ctk.CTkButton(util, text="Sync OpenDB", command=self.run_sync_async, width=110)
        self.sync_btn.pack(side="right", padx=(4, 10), pady=6)

        ctk.CTkButton(util, text="Backup DB", width=95, fg_color="#3b3b3b", command=self.run_backup).pack(side="right", padx=4)
        ctk.CTkButton(util, text="Compare Builds", width=120, fg_color="#2b4a6f", command=self.open_compare_dialog).pack(side="right", padx=4)

        # Main Tabs
        self.tabs = ctk.CTkTabview(self)
        self.tabs.pack(fill="both", expand=True, padx=12, pady=(0, 10))
        self.tab_builder = self.tabs.add("Builder")
        self.tab_inventory = self.tabs.add("My Inventory")
        self.tab_ledger = self.tabs.add("Project Ledger")
        self.tab_prefs = self.tabs.add("Preferences")

        self._build_builder_tab()
        self._build_inventory_tab()
        self._build_ledger_tab()
        self._build_preferences_tab()

    # =========================================================================
    # TAB 1: BUILDER
    # =========================================================================
    def _build_builder_tab(self):
        top = ctk.CTkFrame(self.tab_builder)
        top.pack(fill="x", padx=6, pady=(4, 6))

        ctk.CTkLabel(top, text="Build:").pack(side="left", padx=(8, 4))
        self.build_var = ctk.StringVar(value="-- Unsaved Build --")
        self.build_menu = ctk.CTkOptionMenu(
            top, variable=self.build_var, values=["-- Unsaved Build --"],
            width=190, command=self.on_select_build
        )
        self.build_menu.pack(side="left", padx=4, pady=6)

        ctk.CTkButton(top, text="Save", width=60, command=self.save_current_build).pack(side="left", padx=3)
        ctk.CTkButton(top, text="Clone", width=60, command=self.clone_current_build).pack(side="left", padx=3)
        ctk.CTkButton(top, text="New", width=55, fg_color="#3b3b3b", command=self.new_build).pack(side="left", padx=3)
        ctk.CTkButton(top, text="Delete", width=60, fg_color="#7a2e2e", hover_color="#993838", command=self.delete_current_build).pack(side="left", padx=3)

        # Project Status & Actual Sale (for Ledger)
        ctk.CTkLabel(top, text="Status:").pack(side="left", padx=(14, 4))
        self.status_var = ctk.StringVar(value="Planning")
        ctk.CTkOptionMenu(top, variable=self.status_var, values=BUILD_STATUSES, width=105).pack(side="left", padx=3)

        ctk.CTkLabel(top, text="Sold (£):").pack(side="left", padx=(10, 4))
        self.sold_entry = ctk.CTkEntry(top, width=75, placeholder_text="0.00")
        self.sold_entry.pack(side="left", padx=3)

        ctk.CTkLabel(top, text="Sale Fees (£):").pack(side="left", padx=(8, 4))
        self.sale_fee_entry = ctk.CTkEntry(top, width=70, placeholder_text="0.00")
        self.sale_fee_entry.pack(side="left", padx=3)

        # Parts table
        self.table = ctk.CTkScrollableFrame(self.tab_builder)
        self.table.pack(fill="both", expand=True, padx=6, pady=4)

        headers = ["Category", "Part", "Condition", "Price (£)", "Fees (£)", "Source / Notes", "", "", ""]
        for col, text in enumerate(headers):
            ctk.CTkLabel(self.table, text=text, font=("", 13, "bold")).grid(row=0, column=col, padx=5, pady=6, sticky="w")

        # Action bar
        add_bar = ctk.CTkFrame(self.tab_builder, fg_color="transparent")
        add_bar.pack(fill="x", padx=6, pady=(2, 4))

        self.extra_cat_var = ctk.StringVar(value="Storage")
        ctk.CTkOptionMenu(add_bar, values=EXTRA_CATEGORIES, variable=self.extra_cat_var, width=165).pack(side="left", padx=(0, 8))
        ctk.CTkButton(add_bar, text="+ Add Extra Item", width=130, command=self.add_extra_row).pack(side="left")

        ctk.CTkButton(add_bar, text="Export CSV", width=100, fg_color="#2b4a6f", command=self.export_csv).pack(side="right", padx=(6, 0))
        ctk.CTkButton(add_bar, text="Check Games", width=115, fg_color="#5b3a70", hover_color="#734a8d", command=self.export_to_game_checker).pack(side="right", padx=(6, 0))
        ctk.CTkButton(add_bar, text="Copy Markdown", width=125, fg_color="#2d5a3c", hover_color="#38734b", command=self.copy_markdown).pack(side="right", padx=(6, 0))
        ctk.CTkButton(add_bar, text="Clear All", width=90, fg_color="#6b3434", hover_color="#8a4242", command=self.clear_all).pack(side="right")

        # Bottom summary & compatibility
        bottom = ctk.CTkFrame(self.tab_builder)
        bottom.pack(fill="x", padx=6, pady=(4, 6))

        summary_bar = ctk.CTkFrame(bottom, fg_color="transparent")
        summary_bar.pack(fill="x", padx=10, pady=(8, 4))

        self.total_lbl = ctk.CTkLabel(summary_bar, text="Total: £0.00  |  Est. Wattage: 75W", font=("", 16, "bold"))
        self.total_lbl.pack(side="left")

        fin_frame = ctk.CTkFrame(summary_bar, fg_color="transparent")
        fin_frame.pack(side="right")

        ctk.CTkLabel(fin_frame, text="Budget (£):").pack(side="left", padx=(0, 4))
        self.budget_entry = ctk.CTkEntry(fin_frame, width=80, placeholder_text="Optional")
        self.budget_entry.pack(side="left", padx=(0, 10))
        self.budget_entry.bind("<KeyRelease>", lambda _e: self.recalculate())

        ctk.CTkLabel(fin_frame, text="Target Resale (£):").pack(side="left", padx=(0, 4))
        self.resale_entry = ctk.CTkEntry(fin_frame, width=80, placeholder_text="Optional")
        self.resale_entry.pack(side="left", padx=(0, 10))
        self.resale_entry.bind("<KeyRelease>", lambda _e: self.recalculate())

        self.fin_status_lbl = ctk.CTkLabel(fin_frame, text="", font=("", 13, "bold"))
        self.fin_status_lbl.pack(side="left")

        self.compat_box = ctk.CTkTextbox(bottom, height=90)
        self.compat_box.pack(fill="x", padx=10, pady=(0, 8))
        self.compat_box.insert("1.0", "No compatibility issues detected.")
        self.compat_box.configure(state="disabled")

    def _clear_table_widgets(self):
        for r in self.rows:
            for w in r["widgets"]:
                w.destroy()
        self.rows.clear()

    def clear_all(self):
        self.reset_to_default_rows()
        self.status_lbl.configure(text="Cleared all parts")

    def reset_to_default_rows(self):
        self._clear_table_widgets()
        for ent in (self.budget_entry, self.resale_entry, self.sold_entry, self.sale_fee_entry):
            ent.delete(0, "end")
        self.status_var.set("Planning")
        for cat in DEFAULT_CATEGORIES:
            self._create_row(cat, is_extra=False)
        self.recalculate()

    def _create_row(self, category: str, is_extra: bool = False, saved_data: dict | None = None):
        row_idx = len(self.rows) + 1

        lbl = ctk.CTkLabel(self.table, text=category, width=110, anchor="w")
        lbl.grid(row=row_idx, column=0, padx=5, pady=5, sticky="w")

        part_name = saved_data.get("name", "") if saved_data else ""
        specs = saved_data.get("specs") if saved_data else None
        inv_id = saved_data.get("inventory_id") if saved_data else None

        btn_text = part_name[:42] if part_name else f"Select {category}..."
        part_btn = ctk.CTkButton(self.table, text=btn_text, width=310, anchor="w", fg_color="#2b2b2b")
        part_btn.grid(row=row_idx, column=1, padx=5, pady=5, sticky="w")

        cond_var = ctk.StringVar(value=saved_data.get("condition", self.prefs["default_condition"]) if saved_data else self.prefs["default_condition"])
        cond_menu = ctk.CTkOptionMenu(self.table, values=CONDITIONS, variable=cond_var, width=115)
        cond_menu.grid(row=row_idx, column=2, padx=5, pady=5)

        price_entry = ctk.CTkEntry(self.table, width=85, placeholder_text="0.00")
        price_entry.grid(row=row_idx, column=3, padx=5, pady=5)
        if saved_data and saved_data.get("price"):
            price_entry.insert(0, saved_data["price"])

        fee_entry = ctk.CTkEntry(self.table, width=80, placeholder_text="0.00")
        fee_entry.grid(row=row_idx, column=4, padx=5, pady=5)
        if saved_data and saved_data.get("fee"):
            fee_entry.insert(0, saved_data["fee"])

        source_entry = ctk.CTkEntry(self.table, width=200, placeholder_text="URL or e.g. Vinted, eBay")
        source_entry.grid(row=row_idx, column=5, padx=5, pady=5)
        if saved_data and saved_data.get("source"):
            source_entry.insert(0, saved_data["source"])

        info_btn = ctk.CTkButton(self.table, text="i", width=30, fg_color="#3b3b3b", hover_color="#525252")
        info_btn.grid(row=row_idx, column=6, padx=2, pady=5)

        link_btn = ctk.CTkButton(self.table, text="↗", width=30, fg_color="#2b3d4f", hover_color="#3a536b")
        link_btn.grid(row=row_idx, column=7, padx=2, pady=5)

        clear_btn = ctk.CTkButton(self.table, text="✕", width=30, fg_color="#4a2c2c", hover_color="#6e3b3b")
        clear_btn.grid(row=row_idx, column=8, padx=3, pady=5)

        row_obj = {
            "category": category, "is_extra": is_extra,
            "name": part_name, "specs": specs, "inventory_id": inv_id,
            "btn": part_btn, "cond": cond_var,
            "price": price_entry, "fee": fee_entry, "source": source_entry,
            "widgets": [lbl, part_btn, cond_menu, price_entry, fee_entry, source_entry, info_btn, link_btn, clear_btn],
        }

        part_btn.configure(command=lambda r=row_obj: self.open_picker(r))
        cond_menu.configure(command=lambda _v, r=row_obj: self.on_condition_change(r))
        info_btn.configure(command=lambda r=row_obj: self.open_spec_inspector(r))
        link_btn.configure(command=lambda r=row_obj: self.open_source_link(r))
        clear_btn.configure(command=lambda r=row_obj: self.clear_or_remove_row(r))
        price_entry.bind("<KeyRelease>", lambda _e: self.recalculate())
        fee_entry.bind("<KeyRelease>", lambda _e: self.recalculate())

        self.rows.append(row_obj)

    def add_extra_row(self):
        self._create_row(self.extra_cat_var.get(), is_extra=True)
        self.recalculate()

    def clear_or_remove_row(self, row_obj):
        if row_obj["is_extra"]:
            for w in row_obj["widgets"]:
                w.destroy()
            self.rows.remove(row_obj)
            for idx, r in enumerate(self.rows, start=1):
                for col, w in enumerate(r["widgets"]):
                    w.grid(row=idx, column=col)
        else:
            row_obj["name"] = ""
            row_obj["specs"] = None
            row_obj["inventory_id"] = None
            row_obj["btn"].configure(text=f"Select {row_obj['category']}...")
            row_obj["price"].delete(0, "end")
            row_obj["fee"].delete(0, "end")
            row_obj["source"].delete(0, "end")
        self.recalculate()

    # =========================================================================
    # SPEC INSPECTOR & SOURCE LINK
    # =========================================================================
    def open_spec_inspector(self, row_obj):
        if not row_obj["specs"]:
            self.status_lbl.configure(text=f"No part selected for {row_obj['category']}")
            return
        win = ctk.CTkToplevel(self)
        win.title(f"Specs: {row_obj['name']}")
        win.geometry("560x500")

        box = ctk.CTkTextbox(win, font=("monospace", 12))
        box.pack(fill="both", expand=True, padx=12, pady=12)

        def flatten(obj, prefix=""):
            lines = []
            if isinstance(obj, dict):
                for k, v in obj.items():
                    if k in ("opendb_id", "metadata") and isinstance(v, str):
                        continue
                    key_label = f"{prefix}{k}" if not prefix else f"{prefix}.{k}"
                    if isinstance(v, (dict, list)) and v:
                        lines.extend(flatten(v, key_label))
                    elif v not in (None, "", [], {}):
                        lines.append(f"{key_label}: {v}")
            elif isinstance(obj, list):
                if all(not isinstance(i, (dict, list)) for i in obj):
                    lines.append(f"{prefix}: {', '.join(str(i) for i in obj)}")
                else:
                    for idx, item in enumerate(obj, 1):
                        lines.extend(flatten(item, f"{prefix}[{idx}]"))
            return lines

        text = "\n".join(flatten(row_obj["specs"])) or json.dumps(row_obj["specs"], indent=2)
        box.insert("1.0", f"=== {row_obj['name']} ===\n\n{text}")
        box.configure(state="disabled")

    def open_source_link(self, row_obj):
        text = row_obj["source"].get().strip()
        match = re.search(r"https?://\S+", text)
        if match:
            webbrowser.open(match.group(0))
            return
        if text.startswith("www."):
            webbrowser.open(f"https://{text}")
            return
        self.status_lbl.configure(text="No URL found in Source / Notes for that row")

    # =========================================================================
    # BUILD SAVE / LOAD / COMPARE / EXPORT
    # =========================================================================
    def _serialize_build(self) -> dict:
        return {
            "status": self.status_var.get(),
            "budget": self.budget_entry.get().strip(),
            "resale": self.resale_entry.get().strip(),
            "sold_price": self.sold_entry.get().strip(),
            "sale_fee": self.sale_fee_entry.get().strip(),
            "rows": [
                {
                    "category": r["category"],
                    "is_extra": r["is_extra"],
                    "name": r["name"],
                    "specs": r["specs"],
                    "inventory_id": r.get("inventory_id"),
                    "condition": r["cond"].get(),
                    "price": r["price"].get(),
                    "fee": r["fee"].get(),
                    "source": r["source"].get(),
                }
                for r in self.rows
            ],
        }

    def refresh_builds_dropdown(self, select_name: str | None = None):
        names = list_builds()
        values = names if names else ["-- Unsaved Build --"]
        self.build_menu.configure(values=values)
        if select_name and select_name in values:
            self.build_var.set(select_name)
        elif not names:
            self.build_var.set("-- Unsaved Build --")

    def save_current_build(self):
        name = self.current_build_name
        if not name:
            dialog = ctk.CTkInputDialog(text="Enter a name for this build:", title="Save Build")
            name = (dialog.get_input() or "").strip()
            if not name:
                return
        save_build(name, self._serialize_build())
        # Mark any inventory items used in this build
        for r in self.rows:
            if r.get("inventory_id"):
                set_inventory_in_use(r["inventory_id"], name)
        self.current_build_name = name
        self.refresh_builds_dropdown(select_name=name)
        self.refresh_inventory_tab()
        self.refresh_ledger_tab()
        self.status_lbl.configure(text=f"Saved build: {name}")

    def clone_current_build(self):
        dialog = ctk.CTkInputDialog(text="Enter a name for the cloned build:", title="Clone Build")
        name = (dialog.get_input() or "").strip()
        if not name:
            return
        save_build(name, self._serialize_build())
        self.current_build_name = name
        self.refresh_builds_dropdown(select_name=name)
        self.refresh_ledger_tab()
        self.status_lbl.configure(text=f"Cloned to: {name}")

    def on_select_build(self, name: str):
        if name == "-- Unsaved Build --":
            return
        data = load_build(name)
        if data is None:
            return
        self.current_build_name = name
        self._clear_table_widgets()
        for ent in (self.budget_entry, self.resale_entry, self.sold_entry, self.sale_fee_entry):
            ent.delete(0, "end")

        if isinstance(data, dict):
            rows_data = data.get("rows", [])
            self.status_var.set(data.get("status", "Planning"))
            if data.get("budget"):
                self.budget_entry.insert(0, data["budget"])
            if data.get("resale"):
                self.resale_entry.insert(0, data["resale"])
            if data.get("sold_price"):
                self.sold_entry.insert(0, data["sold_price"])
            if data.get("sale_fee"):
                self.sale_fee_entry.insert(0, data["sale_fee"])
        else:
            rows_data = data
            self.status_var.set("Planning")

        for item in rows_data:
            self._create_row(item["category"], is_extra=item.get("is_extra", False), saved_data=item)
        self.recalculate()
        self.tabs.set("Builder")
        self.status_lbl.configure(text=f"Loaded build: {name}")

    def new_build(self):
        self.current_build_name = None
        self.build_var.set("-- Unsaved Build --")
        self.reset_to_default_rows()
        self.status_lbl.configure(text="Started new build")

    def delete_current_build(self):
        if not self.current_build_name:
            return
        name = self.current_build_name
        delete_build(name)
        self.new_build()
        self.refresh_builds_dropdown()
        self.refresh_ledger_tab()
        self.status_lbl.configure(text=f"Deleted build: {name}")

    def copy_markdown(self):
        title = self.current_build_name or "PC Build"
        lines = [
            f"### {title}", "",
            "| Category | Part | Condition | Price | Fees | Source |",
            "| :--- | :--- | :--- | ---: | ---: | :--- |",
        ]
        total = 0.0
        for r in self.rows:
            if not r["name"] and not r["price"].get().strip():
                continue
            p = self._parse_float(r["price"].get())
            f = self._parse_float(r["fee"].get())
            total += p + f
            lines.append(f"| {r['category']} | {r['name'] or '(Unselected)'} | {r['cond'].get()} | £{p:,.2f} | £{f:,.2f} | {r['source'].get().strip() or '-'} |")

        _e, _w, watts = check_compatibility(self.rows)
        lines.extend(["", f"**Total Cost:** £{total:,.2f} | **Est. Wattage:** {watts}W"])
        resale = self._parse_float(self.resale_entry.get(), allow_none=True)
        if resale is not None:
            lines.append(f"**Target Resale:** £{resale:,.2f} | **Est. Profit:** £{resale - total:,.2f}")

        self.clipboard_clear()
        self.clipboard_append("\n".join(lines))
        self.status_lbl.configure(text="Copied Markdown spec sheet to clipboard!")

    def export_csv(self):
        default_name = f"{(self.current_build_name or 'pc_build').replace(' ', '_')}.csv"
        filepath = filedialog.asksaveasfilename(
            defaultextension=".csv", initialfile=default_name,
            filetypes=[("CSV files", "*.csv")]
        )
        if not filepath:
            return
        with open(filepath, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["Category", "Part", "Condition", "Price (£)", "Fees (£)", "Subtotal (£)", "Source / Notes"])
            total = 0.0
            for r in self.rows:
                if not r["name"] and not r["price"].get().strip():
                    continue
                p = self._parse_float(r["price"].get())
                fee = self._parse_float(r["fee"].get())
                total += p + fee
                writer.writerow([r["category"], r["name"], r["cond"].get(), f"{p:.2f}", f"{fee:.2f}", f"{p + fee:.2f}", r["source"].get().strip()])
            writer.writerow(["", "", "", "", "TOTAL", f"{total:.2f}", ""])
        self.status_lbl.configure(text=f"Exported CSV to {Path(filepath).name}")

    def export_to_game_checker(self):
        cpu_name = ""
        gpu_name = ""
        total_ram = 0
        for r in self.rows:
            if r["category"] == "CPU" and r["name"] and not cpu_name:
                cpu_name = r["name"]
            elif r["category"] == "GPU" and r["name"] and not gpu_name:
                gpu_name = r["name"]
            elif r["category"] == "RAM" and r["name"]:
                specs = r.get("specs") or {}
                cap = specs.get("capacity")
                if isinstance(cap, (int, float)) and cap > 0:
                    total_ram += int(cap)
                else:
                    m = re.search(r"(\d+)\s*GB", r["name"], re.I)
                    if m:
                        total_ram += int(m.group(1))

        payload = {
            "build_name": self.current_build_name or "Current Build",
            "cpu": cpu_name,
            "gpu": gpu_name,
            "ram_gb": total_ram or 16,
        }
        export_path = Path("exported_build.json")
        export_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        subprocess.Popen([sys.executable, "game_checker.py", str(export_path)])
        self.status_lbl.configure(text="Launched Steam Game Checker with current build!")

    def run_backup(self):
        dest = backup_db()
        self.status_lbl.configure(text=f"Database backed up to {dest}")

    # =========================================================================
    # SIDE-BY-SIDE BUILD COMPARISON
    # =========================================================================
    def open_compare_dialog(self):
        names = list_builds()
        if len(names) < 2:
            self.status_lbl.configure(text="Save at least 2 builds to compare them.")
            return

        win = ctk.CTkToplevel(self)
        win.title("Compare Saved Builds")
        win.geometry("820x560")

        bar = ctk.CTkFrame(win, fg_color="transparent")
        bar.pack(fill="x", padx=12, pady=10)

        var_a = ctk.StringVar(value=names[0])
        var_b = ctk.StringVar(value=names[1])
        ctk.CTkLabel(bar, text="Build A:").pack(side="left", padx=(0, 4))
        ctk.CTkOptionMenu(bar, variable=var_a, values=names, width=220).pack(side="left", padx=(0, 14))
        ctk.CTkLabel(bar, text="Build B:").pack(side="left", padx=(0, 4))
        ctk.CTkOptionMenu(bar, variable=var_b, values=names, width=220).pack(side="left", padx=(0, 14))

        out = ctk.CTkTextbox(win, font=("monospace", 12))
        out.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        def run_compare(*_):
            def summarize(bname):
                raw = load_build(bname)
                rows = raw.get("rows", []) if isinstance(raw, dict) else (raw or [])
                total = sum(self._parse_float(r.get("price")) + self._parse_float(r.get("fee")) for r in rows)
                _e, _w, watts = check_compatibility(rows)
                parts = {}
                for r in rows:
                    if r.get("name"):
                        parts.setdefault(r["category"], []).append(r["name"])
                return total, watts, parts

            tot_a, w_a, parts_a = summarize(var_a.get())
            tot_b, w_b, parts_b = summarize(var_b.get())
            diff_cost = tot_b - tot_a
            diff_w = w_b - w_a

            lines = [
                f"BUILD A: {var_a.get():<30}  Total: £{tot_a:,.2f}  |  Est. Wattage: {w_a}W",
                f"BUILD B: {var_b.get():<30}  Total: £{tot_b:,.2f}  |  Est. Wattage: {w_b}W",
                f"DELTA (B - A): {'+' if diff_cost >= 0 else '-'}£{abs(diff_cost):,.2f}  |  {'+' if diff_w >= 0 else ''}{diff_w}W",
                "=" * 88,
            ]
            cats = list(dict.fromkeys(list(parts_a.keys()) + list(parts_b.keys())))
            for cat in cats:
                pa = ", ".join(parts_a.get(cat, ["-"]))
                pb = ", ".join(parts_b.get(cat, ["-"]))
                marker = "  " if pa == pb else "* "
                lines.append(f"{marker}{cat:<14} | A: {pa[:32]:<32} | B: {pb[:32]}")

            out.configure(state="normal")
            out.delete("1.0", "end")
            out.insert("1.0", "\n".join(lines))
            out.configure(state="disabled")

        ctk.CTkButton(bar, text="Compare", width=90, command=run_compare).pack(side="left")
        run_compare()

    # =========================================================================
    # PICKER (WITH "FROM MY INVENTORY" & "COMPATIBLE ONLY")
    # =========================================================================
    def open_picker(self, row_obj):
        category = row_obj["category"]
        win = ctk.CTkToplevel(self)
        win.title(f"Select {category}")
        win.geometry("660x540")

        top_bar = ctk.CTkFrame(win, fg_color="transparent")
        top_bar.pack(fill="x", padx=10, pady=(10, 4))

        search_var = ctk.StringVar()
        ctk.CTkEntry(top_bar, textvariable=search_var, placeholder_text=f"Search {category}...").pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(top_bar, text="+ Add Custom Part", width=140, command=lambda: self.open_custom_part_dialog(row_obj, win)).pack(side="right")

        filter_bar = ctk.CTkFrame(win, fg_color="transparent")
        filter_bar.pack(fill="x", padx=12, pady=(0, 6))

        compat_only_var = ctk.BooleanVar(value=self.prefs.get("compat_only_default", True))
        ctk.CTkCheckBox(filter_bar, text="Compatible Only", variable=compat_only_var, command=lambda: refresh()).pack(side="left", padx=(0, 16))

        inv_only_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(filter_bar, text="From My Inventory", variable=inv_only_var, command=lambda: refresh()).pack(side="left")

        results_frame = ctk.CTkScrollableFrame(win)
        results_frame.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        def refresh(*_):
            for w in results_frame.winfo_children():
                w.destroy()

            if inv_only_var.get():
                items = list_inventory(category=category, query=search_var.get())
                shown = 0
                for item in items:
                    if compat_only_var.get() and item["specs"] and not is_part_compatible(category, item["specs"], self.rows, row_obj):
                        continue
                    status_tag = f" [In: {item['in_use']}]" if item["in_use"] else " [Available]"
                    label = f"{item['name']} — £{item['paid']:,.2f} ({item['condition']}){status_tag}"
                    ctk.CTkButton(
                        results_frame, text=label, anchor="w", fg_color="transparent",
                        command=lambda it=item: self.select_inventory_part(row_obj, it, win)
                    ).pack(fill="x", pady=2)
                    shown += 1
                if shown == 0:
                    ctk.CTkLabel(results_frame, text=f"No matching {category} parts in My Inventory.").pack(pady=20)
                return

            limit = 250 if compat_only_var.get() else 50
            results = search_parts(category, search_var.get(), limit=limit)
            shown = 0
            for _id, name, specs, is_custom in results:
                if compat_only_var.get() and not is_part_compatible(category, specs, self.rows, row_obj):
                    continue
                label = f"[Custom] {name}" if is_custom else name
                ctk.CTkButton(
                    results_frame, text=label, anchor="w", fg_color="transparent",
                    command=lambda n=name, s=specs: self.select_part(row_obj, n, s, win)
                ).pack(fill="x", pady=2)
                shown += 1
                if shown >= 50:
                    break
            if shown == 0:
                ctk.CTkLabel(results_frame, text="No compatible parts found. Uncheck 'Compatible Only' or use '+ Add Custom Part'.").pack(pady=20)

        search_var.trace_add("write", refresh)
        refresh()

    def select_part(self, row_obj, name, specs, win):
        row_obj["name"] = name
        row_obj["specs"] = specs
        row_obj["inventory_id"] = None
        row_obj["btn"].configure(text=name[:42])
        win.destroy()
        self.recalculate()

    def select_inventory_part(self, row_obj, item: dict, win):
        row_obj["name"] = item["name"]
        row_obj["specs"] = item["specs"]
        row_obj["inventory_id"] = item["id"]
        row_obj["btn"].configure(text=item["name"][:42])
        row_obj["cond"].set(item["condition"] if item["condition"] in CONDITIONS else "Used")
        row_obj["price"].delete(0, "end")
        row_obj["price"].insert(0, f"{item['paid']:.2f}")
        row_obj["fee"].delete(0, "end")
        row_obj["fee"].insert(0, "0.00")
        row_obj["source"].delete(0, "end")
        row_obj["source"].insert(0, f"My Inventory ({item['notes']})" if item["notes"] else "My Inventory")
        win.destroy()
        self.recalculate()

    def open_custom_part_dialog(self, row_obj, picker_win):
        category = row_obj["category"]
        dlg = ctk.CTkToplevel(picker_win)
        dlg.title(f"Add Custom {category}")
        dlg.geometry("420x440")

        fields = {}
        def add_field(key, label, placeholder=""):
            ctk.CTkLabel(dlg, text=label, anchor="w").pack(fill="x", padx=16, pady=(8, 0))
            ent = ctk.CTkEntry(dlg, placeholder_text=placeholder)
            ent.pack(fill="x", padx=16, pady=(2, 4))
            fields[key] = ent

        add_field("name", "Part Name *", f"e.g. Custom {category}")
        if category in ("CPU", "Motherboard"):
            add_field("socket", "Socket", "e.g. AM5, LGA1700, LGA2011-3")
        if category in ("RAM", "Motherboard"):
            add_field("ram_type", "Memory Type", "e.g. DDR4, DDR5, DDR3")
        if category in ("Motherboard", "Case"):
            add_field("form_factor", "Form Factor", "e.g. ATX, Micro-ATX, Mini-ITX")
        if category in ("CPU", "GPU"):
            add_field("tdp", "TDP (Watts)", "e.g. 65 or 250")
        if category == "PSU":
            add_field("wattage", "Wattage (W)", "e.g. 650")
        if category == "GPU":
            add_field("length", "GPU Length (mm)", "e.g. 267")
        if category == "Case":
            add_field("max_video_card_length", "Max GPU Length (mm)", "e.g. 340")
            add_field("max_cpu_cooler_height", "Max Cooler Height (mm)", "e.g. 165")
        if category == "Cooler":
            add_field("height", "Cooler Height (mm)", "e.g. 47")

        def save_custom():
            name = fields["name"].get().strip()
            if not name:
                return
            specs = {}
            for k, ent in fields.items():
                if k == "name":
                    continue
                val = ent.get().strip()
                if not val:
                    continue
                if k in ("tdp", "wattage", "length", "max_video_card_length", "max_cpu_cooler_height", "height"):
                    try:
                        val = float(val)
                    except ValueError:
                        continue
                if k == "ram_type" and category == "Motherboard":
                    specs["memory"] = {"ram_type": val.upper()}
                else:
                    specs[k] = val

            _id, saved_name, saved_specs = add_custom_part(category, name, specs)
            dlg.destroy()
            self.select_part(row_obj, saved_name, saved_specs, picker_win)

        ctk.CTkButton(dlg, text="Save & Select Part", command=save_custom).pack(pady=16)

    # =========================================================================
    # TAB 2: MY INVENTORY ("MY BIN")
    # =========================================================================
    def _build_inventory_tab(self):
        top = ctk.CTkFrame(self.tab_inventory)
        top.pack(fill="x", padx=6, pady=6)

        ctk.CTkButton(top, text="+ Add Part to Inventory", width=170, command=self.open_add_inventory_dialog).pack(side="left", padx=8, pady=6)
        self.inv_summary_lbl = ctk.CTkLabel(top, text="0 items | Total Stock Value: £0.00", font=("", 13, "bold"))
        self.inv_summary_lbl.pack(side="right", padx=12)

        self.inv_frame = ctk.CTkScrollableFrame(self.tab_inventory)
        self.inv_frame.pack(fill="both", expand=True, padx=6, pady=4)

    def refresh_inventory_tab(self):
        for w in self.inv_frame.winfo_children():
            w.destroy()

        headers = ["Category", "Part Name", "Paid (£)", "Condition", "Status", "Notes", ""]
        for col, text in enumerate(headers):
            ctk.CTkLabel(self.inv_frame, text=text, font=("", 13, "bold")).grid(row=0, column=col, padx=8, pady=6, sticky="w")

        items = list_inventory()
        total_val = sum(i["paid"] for i in items)
        self.inv_summary_lbl.configure(text=f"{len(items)} items | Total Stock Value: £{total_val:,.2f}")

        for idx, item in enumerate(items, start=1):
            ctk.CTkLabel(self.inv_frame, text=item["category"], width=100, anchor="w").grid(row=idx, column=0, padx=8, pady=4, sticky="w")
            ctk.CTkLabel(self.inv_frame, text=item["name"][:48], width=310, anchor="w").grid(row=idx, column=1, padx=8, pady=4, sticky="w")
            ctk.CTkLabel(self.inv_frame, text=f"£{item['paid']:,.2f}", width=80, anchor="w").grid(row=idx, column=2, padx=8, pady=4, sticky="w")
            ctk.CTkLabel(self.inv_frame, text=item["condition"], width=90, anchor="w").grid(row=idx, column=3, padx=8, pady=4, sticky="w")

            status_txt = f"In: {item['in_use']}" if item["in_use"] else "Available"
            status_col = "#facc15" if item["in_use"] else "#4ade80"
            ctk.CTkLabel(self.inv_frame, text=status_txt, text_color=status_col, width=140, anchor="w").grid(row=idx, column=4, padx=8, pady=4, sticky="w")
            ctk.CTkLabel(self.inv_frame, text=item["notes"][:35], width=220, anchor="w").grid(row=idx, column=5, padx=8, pady=4, sticky="w")

            btn_box = ctk.CTkFrame(self.inv_frame, fg_color="transparent")
            btn_box.grid(row=idx, column=6, padx=4, pady=4)
            if item["in_use"]:
                ctk.CTkButton(btn_box, text="Free", width=50, fg_color="#3b3b3b", command=lambda i=item["id"]: self._free_inv_item(i)).pack(side="left", padx=2)
            ctk.CTkButton(btn_box, text="✕", width=30, fg_color="#6b3434", command=lambda i=item["id"]: self._del_inv_item(i)).pack(side="left", padx=2)

    def _free_inv_item(self, item_id: str):
        set_inventory_in_use(item_id, "")
        self.refresh_inventory_tab()

    def _del_inv_item(self, item_id: str):
        delete_inventory_item(item_id)
        self.refresh_inventory_tab()

    def open_add_inventory_dialog(self):
        dlg = ctk.CTkToplevel(self)
        dlg.title("Add Part to My Inventory")
        dlg.geometry("460x430")

        selected = {"specs": {}}

        ctk.CTkLabel(dlg, text="Category", anchor="w").pack(fill="x", padx=16, pady=(10, 0))
        cat_var = ctk.StringVar(value="GPU")
        ctk.CTkOptionMenu(dlg, values=ALL_CATEGORIES, variable=cat_var).pack(fill="x", padx=16, pady=4)

        ctk.CTkLabel(dlg, text="Part Name (or search OpenDB)", anchor="w").pack(fill="x", padx=16, pady=(8, 0))
        name_row = ctk.CTkFrame(dlg, fg_color="transparent")
        name_row.pack(fill="x", padx=16, pady=4)
        name_ent = ctk.CTkEntry(name_row, placeholder_text="e.g. EVGA GTX Titan X 12GB")
        name_ent.pack(side="left", fill="x", expand=True, padx=(0, 6))

        def pick_from_db():
            pwin = ctk.CTkToplevel(dlg)
            pwin.title(f"Pick {cat_var.get()} from OpenDB")
            pwin.geometry("520x420")
            qvar = ctk.StringVar()
            ctk.CTkEntry(pwin, textvariable=qvar, placeholder_text="Search...").pack(fill="x", padx=10, pady=8)
            rf = ctk.CTkScrollableFrame(pwin)
            rf.pack(fill="both", expand=True, padx=10, pady=(0, 10))

            def ref(*_):
                for w in rf.winfo_children():
                    w.destroy()
                for _id, n, s, _c in search_parts(cat_var.get(), qvar.get(), limit=40):
                    ctk.CTkButton(rf, text=n, anchor="w", fg_color="transparent",
                                  command=lambda nm=n, sp=s: (name_ent.delete(0, "end"), name_ent.insert(0, nm), selected.update({"specs": sp}), pwin.destroy())).pack(fill="x", pady=1)
            qvar.trace_add("write", ref)
            ref()

        ctk.CTkButton(name_row, text="Search DB", width=90, command=pick_from_db).pack(side="right")

        ctk.CTkLabel(dlg, text="Price Paid (£)", anchor="w").pack(fill="x", padx=16, pady=(8, 0))
        paid_ent = ctk.CTkEntry(dlg, placeholder_text="0.00")
        paid_ent.pack(fill="x", padx=16, pady=4)

        ctk.CTkLabel(dlg, text="Condition", anchor="w").pack(fill="x", padx=16, pady=(8, 0))
        cond_var = ctk.StringVar(value="Used")
        ctk.CTkOptionMenu(dlg, values=["New", "Used", "Refurbished"], variable=cond_var).pack(fill="x", padx=16, pady=4)

        ctk.CTkLabel(dlg, text="Notes", anchor="w").pack(fill="x", padx=16, pady=(8, 0))
        notes_ent = ctk.CTkEntry(dlg, placeholder_text="e.g. Repasted MX-4, tested OCCT")
        notes_ent.pack(fill="x", padx=16, pady=4)

        def save_inv():
            name = name_ent.get().strip()
            if not name:
                return
            add_inventory_item(cat_var.get(), name, selected["specs"], self._parse_float(paid_ent.get()), cond_var.get(), notes_ent.get().strip())
            dlg.destroy()
            self.refresh_inventory_tab()
            self.status_lbl.configure(text=f"Added to inventory: {name}")

        ctk.CTkButton(dlg, text="Add to Inventory", command=save_inv).pack(pady=16)

    # =========================================================================
    # TAB 3: PROJECT LEDGER
    # =========================================================================
    def _build_ledger_tab(self):
        top = ctk.CTkFrame(self.tab_ledger)
        top.pack(fill="x", padx=6, pady=6)

        self.ledger_summary_lbl = ctk.CTkLabel(top, text="Sold Builds: 0 | Total Spent: £0.00 | Revenue: £0.00 | Net Profit: £0.00", font=("", 14, "bold"))
        self.ledger_summary_lbl.pack(side="left", padx=12, pady=8)

        ctk.CTkButton(top, text="Refresh", width=80, command=self.refresh_ledger_tab).pack(side="right", padx=10)

        self.ledger_frame = ctk.CTkScrollableFrame(self.tab_ledger)
        self.ledger_frame.pack(fill="both", expand=True, padx=6, pady=4)

    def refresh_ledger_tab(self):
        for w in self.ledger_frame.winfo_children():
            w.destroy()

        headers = ["Build Name", "Status", "Build Cost (£)", "Sold Price (£)", "Sale Fees (£)", "Net Profit (£)", "Updated", ""]
        for col, text in enumerate(headers):
            ctk.CTkLabel(self.ledger_frame, text=text, font=("", 13, "bold")).grid(row=0, column=col, padx=10, pady=6, sticky="w")

        builds = list_builds_detailed()
        sold_count = 0
        tot_spent = 0.0
        tot_rev = 0.0
        tot_profit = 0.0

        for idx, (name, data, updated) in enumerate(builds, start=1):
            rows = data.get("rows", [])
            cost = sum(self._parse_float(r.get("price")) + self._parse_float(r.get("fee")) for r in rows)
            status = data.get("status", "Planning")
            sold = self._parse_float(data.get("sold_price"), allow_none=True)
            sale_fee = self._parse_float(data.get("sale_fee"))

            if status == "Sold" and sold is not None:
                profit = sold - sale_fee - cost
                sold_count += 1
                tot_spent += cost
                tot_rev += sold
                tot_profit += profit
                profit_txt = f"{'+' if profit >= 0 else '-'}£{abs(profit):,.2f}"
                profit_col = "#4ade80" if profit >= 0 else "#f87171"
            else:
                profit_txt = "-"
                profit_col = "#9ca3af"

            ctk.CTkLabel(self.ledger_frame, text=name, width=210, anchor="w").grid(row=idx, column=0, padx=10, pady=5, sticky="w")
            ctk.CTkLabel(self.ledger_frame, text=status, width=90, anchor="w").grid(row=idx, column=1, padx=10, pady=5, sticky="w")
            ctk.CTkLabel(self.ledger_frame, text=f"£{cost:,.2f}", width=100, anchor="w").grid(row=idx, column=2, padx=10, pady=5, sticky="w")
            ctk.CTkLabel(self.ledger_frame, text=f"£{sold:,.2f}" if sold is not None else "-", width=100, anchor="w").grid(row=idx, column=3, padx=10, pady=5, sticky="w")
            ctk.CTkLabel(self.ledger_frame, text=f"£{sale_fee:,.2f}" if sold is not None else "-", width=90, anchor="w").grid(row=idx, column=4, padx=10, pady=5, sticky="w")
            ctk.CTkLabel(self.ledger_frame, text=profit_txt, text_color=profit_col, width=100, anchor="w", font=("", 13, "bold")).grid(row=idx, column=5, padx=10, pady=5, sticky="w")
            ctk.CTkLabel(self.ledger_frame, text=updated[:10], width=90, anchor="w").grid(row=idx, column=6, padx=10, pady=5, sticky="w")
            ctk.CTkButton(self.ledger_frame, text="Open", width=65, command=lambda n=name: self.on_select_build(n)).grid(row=idx, column=7, padx=6, pady=5)

        sign = "+" if tot_profit >= 0 else "-"
        self.ledger_summary_lbl.configure(
            text=f"Sold Builds: {sold_count}  |  Spent: £{tot_spent:,.2f}  |  Revenue: £{tot_rev:,.2f}  |  Net Profit: {sign}£{abs(tot_profit):,.2f}"
        )

    # =========================================================================
    # SYNC & RECALCULATION
    # =========================================================================
    def run_sync_async(self):
        self.sync_btn.configure(state="disabled")
        def worker():
            sync_opendb(lambda msg: self.after(0, lambda: self.status_lbl.configure(text=msg)))
            self.after(0, lambda: self.sync_btn.configure(state="normal"))
        threading.Thread(target=worker, daemon=True).start()

    def on_condition_change(self, row_obj):
        if row_obj["cond"].get() == "Owned (£0)":
            row_obj["price"].delete(0, "end")
            row_obj["price"].insert(0, "0")
            row_obj["fee"].delete(0, "end")
            row_obj["fee"].insert(0, "0")
        self.recalculate()

    @staticmethod
    def _parse_float(val, allow_none: bool = False):
        val = str(val or "").strip()
        if not val:
            return None if allow_none else 0.0
        try:
            return float(val)
        except ValueError:
            return None if allow_none else 0.0

    def recalculate(self):
        total = 0.0
        for r in self.rows:
            total += self._parse_float(r["price"].get())
            total += self._parse_float(r["fee"].get())

        errors, warnings, watts = check_compatibility(self.rows)
        c = self.prefs.get("currency", "£")
        self.total_lbl.configure(text=f"Total: {c}{total:,.2f}  |  Est. Wattage: {watts}W")

        fin_parts = []
        color = "#4ade80"

        budget = self._parse_float(self.budget_entry.get(), allow_none=True)
        if budget is not None:
            rem = budget - total
            if rem >= 0:
                fin_parts.append(f"Budget Left: £{rem:,.2f}")
            else:
                fin_parts.append(f"Over Budget: £{abs(rem):,.2f}")
                color = "#f87171"

        resale = self._parse_float(self.resale_entry.get(), allow_none=True)
        if resale is not None:
            profit = resale - total
            margin = (profit / resale * 100) if resale > 0 else 0
            sign = "+" if profit >= 0 else "-"
            fin_parts.append(f"Est. Profit: {sign}£{abs(profit):,.2f} ({margin:.0f}%)")
            if profit <= 0:
                color = "#f87171"

        self.fin_status_lbl.configure(text="  |  ".join(fin_parts), text_color=color)

        lines = [f"[ERROR] {e}" for e in errors] + [f"[WARN] {w}" for w in warnings]
        text = "\n".join(lines) if lines else "All selected parts look compatible."

        self.compat_box.configure(state="normal")
        self.compat_box.delete("1.0", "end")
        self.compat_box.insert("1.0", text)
        self.compat_box.configure(state="disabled")


    # =========================================================================
    # TAB 4: PREFERENCES
    # =========================================================================
    def _load_prefs(self) -> dict:
        prefs = dict(DEFAULT_PREFS)
        if PREFS_PATH.exists():
            try:
                prefs.update(json.loads(PREFS_PATH.read_text(encoding="utf-8")))
            except Exception:
                pass
        return prefs

    def _save_prefs(self):
        PREFS_PATH.write_text(json.dumps(self.prefs, indent=2), encoding="utf-8")

    def _apply_scaling(self, scale_str: str):
        try:
            val = int(scale_str.replace("%", "")) / 100.0
            ctk.set_widget_scaling(val)
        except Exception:
            pass

    def apply_color_combo(self, combo_name: str):
        palette = COLOR_COMBOS.get(combo_name)
        if not palette:
            return
        self.configure(fg_color=palette["bg"])
        skip_colors = {"#7a2e2e", "#6b3434", "#4a2c2c", "#2d5a3c", "#5b3a70", "#2b4a6f", "#2b3d4f", "#3b3b3b", "#2b2b2b", "transparent"}

        def style_widget(widget):
            try:
                if isinstance(widget, ctk.CTkFrame):
                    cur = widget.cget("fg_color")
                    if cur != "transparent":
                        widget.configure(fg_color=palette["frame"])
                elif isinstance(widget, ctk.CTkButton):
                    cur = widget.cget("fg_color")
                    if not (isinstance(cur, str) and cur in skip_colors):
                        widget.configure(fg_color=palette["accent"], hover_color=palette["hover"])
                elif isinstance(widget, ctk.CTkOptionMenu):
                    widget.configure(fg_color=palette["accent"], button_color=palette["hover"])
            except Exception:
                pass
            for child in widget.winfo_children():
                style_widget(child)

        style_widget(self)

    def _build_preferences_tab(self):
        container = ctk.CTkScrollableFrame(self.tab_prefs)
        container.pack(fill="both", expand=True, padx=10, pady=10)

        ctk.CTkLabel(container, text="Appearance & Theme", font=("", 16, "bold")).grid(row=0, column=0, columnspan=3, sticky="w", padx=12, pady=(8, 10))

        # Colour Combo selector + Random button
        ctk.CTkLabel(container, text="Colour Combo (10 Presets):", anchor="w").grid(row=1, column=0, sticky="w", padx=12, pady=8)
        self.pref_combo_var = ctk.StringVar(value=self.prefs["color_combo"])
        ctk.CTkOptionMenu(
            container, variable=self.pref_combo_var, values=list(COLOR_COMBOS.keys()), width=210,
            command=self._on_pref_combo_change
        ).grid(row=1, column=1, sticky="w", padx=8, pady=8)
        ctk.CTkButton(container, text="Random Combo", width=130, command=self._pick_random_combo).grid(row=1, column=2, sticky="w", padx=8, pady=8)

        # Appearance Mode
        ctk.CTkLabel(container, text="Appearance Mode:", anchor="w").grid(row=2, column=0, sticky="w", padx=12, pady=8)
        self.pref_app_var = ctk.StringVar(value=self.prefs["appearance"])
        ctk.CTkSegmentedButton(
            container, values=["Dark", "Light", "System"], variable=self.pref_app_var,
            command=self._on_pref_appearance_change
        ).grid(row=2, column=1, columnspan=2, sticky="w", padx=8, pady=8)

        # UI Scaling
        ctk.CTkLabel(container, text="UI Scaling:", anchor="w").grid(row=3, column=0, sticky="w", padx=12, pady=8)
        self.pref_scale_var = ctk.StringVar(value=self.prefs["scaling"])
        ctk.CTkOptionMenu(
            container, variable=self.pref_scale_var, values=["85%", "90%", "100%", "110%", "120%"], width=120,
            command=self._on_pref_scale_change
        ).grid(row=3, column=1, sticky="w", padx=8, pady=8)

        ctk.CTkLabel(container, text="Builder Defaults", font=("", 16, "bold")).grid(row=4, column=0, columnspan=3, sticky="w", padx=12, pady=(20, 10))

        # Currency
        ctk.CTkLabel(container, text="Currency Symbol:", anchor="w").grid(row=5, column=0, sticky="w", padx=12, pady=8)
        self.pref_curr_var = ctk.StringVar(value=self.prefs["currency"])
        ctk.CTkSegmentedButton(
            container, values=["£", "$", "€"], variable=self.pref_curr_var,
            command=self._on_pref_currency_change
        ).grid(row=5, column=1, sticky="w", padx=8, pady=8)

        # Default Condition
        ctk.CTkLabel(container, text="Default Part Condition:", anchor="w").grid(row=6, column=0, sticky="w", padx=12, pady=8)
        self.pref_cond_var = ctk.StringVar(value=self.prefs["default_condition"])
        ctk.CTkOptionMenu(
            container, variable=self.pref_cond_var, values=CONDITIONS, width=160,
            command=self._on_pref_cond_change
        ).grid(row=6, column=1, sticky="w", padx=8, pady=8)

        # Default Compatible Only
        self.pref_compat_var = ctk.BooleanVar(value=self.prefs["compat_only_default"])
        ctk.CTkCheckBox(
            container, text="Enable 'Compatible Only' by default in Part Picker",
            variable=self.pref_compat_var, command=self._on_pref_compat_change
        ).grid(row=7, column=0, columnspan=3, sticky="w", padx=12, pady=12)

        # Reset button
        ctk.CTkButton(
            container, text="Reset Preferences to Default", width=200,
            fg_color="#6b3434", hover_color="#8a4242", command=self._reset_prefs
        ).grid(row=8, column=0, columnspan=2, sticky="w", padx=12, pady=(18, 8))

    def _on_pref_combo_change(self, val: str):
        self.prefs["color_combo"] = val
        self._save_prefs()
        self.apply_color_combo(val)
        self.status_lbl.configure(text=f"Theme set to: {val}")

    def _pick_random_combo(self):
        choices = [k for k in COLOR_COMBOS.keys() if k != self.prefs["color_combo"]]
        chosen = random.choice(choices)
        self.pref_combo_var.set(chosen)
        self._on_pref_combo_change(chosen)

    def _on_pref_appearance_change(self, val: str):
        self.prefs["appearance"] = val
        self._save_prefs()
        ctk.set_appearance_mode(val.lower())
        self.apply_color_combo(self.prefs["color_combo"])

    def _on_pref_scale_change(self, val: str):
        self.prefs["scaling"] = val
        self._save_prefs()
        self._apply_scaling(val)

    def _on_pref_currency_change(self, val: str):
        self.prefs["currency"] = val
        self._save_prefs()
        self.recalculate()
        self.status_lbl.configure(text=f"Currency set to {val}")

    def _on_pref_cond_change(self, val: str):
        self.prefs["default_condition"] = val
        self._save_prefs()

    def _on_pref_compat_change(self):
        self.prefs["compat_only_default"] = self.pref_compat_var.get()
        self._save_prefs()

    def _reset_prefs(self):
        self.prefs = dict(DEFAULT_PREFS)
        self._save_prefs()
        self.pref_combo_var.set(self.prefs["color_combo"])
        self.pref_app_var.set(self.prefs["appearance"])
        self.pref_scale_var.set(self.prefs["scaling"])
        self.pref_curr_var.set(self.prefs["currency"])
        self.pref_cond_var.set(self.prefs["default_condition"])
        self.pref_compat_var.set(self.prefs["compat_only_default"])
        ctk.set_appearance_mode("dark")
        self._apply_scaling("100%")
        self.apply_color_combo(self.prefs["color_combo"])
        self.recalculate()
        self.status_lbl.configure(text="Preferences reset to defaults")


if __name__ == "__main__":
    PCPickerApp().mainloop()
