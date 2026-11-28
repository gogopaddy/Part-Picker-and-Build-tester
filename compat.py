import re

FORM_FACTOR_ORDER = {
    "MINI-ITX": 1,
    "MICRO-ATX": 2,
    "MATX": 2,
    "ATX": 3,
    "EATX": 4,
    "E-ATX": 4,
}


def _norm(val) -> str:
    return re.sub(r"[\s\-_]+", "", str(val or "")).upper()


def _get_mobo_ram_type(mobo: dict) -> str:
    mem = mobo.get("memory", {})
    if isinstance(mem, dict) and mem.get("ram_type"):
        return str(mem["ram_type"]).upper()
    return str(mobo.get("ram_type") or "").upper()


def _get_mobo_ram_slots(mobo: dict) -> int | None:
    mem = mobo.get("memory", {})
    if isinstance(mem, dict) and isinstance(mem.get("slots"), int):
        return mem["slots"]
    return mobo.get("memory_slots") if isinstance(mobo.get("memory_slots"), int) else None


def _get_mobo_m2_slots(mobo: dict) -> int | None:
    m2 = mobo.get("m2_slots")
    if isinstance(m2, list):
        return len(m2)
    if isinstance(m2, int):
        return m2
    return None


def _get_mobo_pcie_x16_slots(mobo: dict) -> int | None:
    slots = mobo.get("pcie_slots") or mobo.get("expansion_slots")
    if isinstance(slots, list):
        count = 0
        for s in slots:
            if isinstance(s, dict):
                lanes = str(s.get("lanes") or s.get("size") or s.get("type") or "").upper()
                if "16" in lanes:
                    count += int(s.get("quantity") or 1)
            elif isinstance(s, str) and "16" in s.upper():
                count += 1
        return count if count > 0 else None
    return None


def _get_ram_modules(ram: dict) -> int:
    mods = ram.get("modules")
    if isinstance(mods, dict) and isinstance(mods.get("quantity"), int):
        return mods["quantity"]
    if isinstance(mods, int):
        return mods
    return 0


def _is_m2_drive(storage: dict) -> bool:
    ff = str(storage.get("form_factor") or "").upper()
    iface = str(storage.get("interface") or "").upper()
    return "M.2" in ff or "M.2" in iface or "NVME" in iface


def _case_supports_mobo(case: dict, mobo_ff: str) -> bool | None:
    if not mobo_ff:
        return None
    mobo_key = mobo_ff.strip().upper().replace("MICRO ATX", "MICRO-ATX").replace("MINI ITX", "MINI-ITX")
    supported = case.get("supported_motherboard_form_factors") or case.get("form_factor")
    if isinstance(supported, list) and supported:
        norm_supported = [_norm(s) for s in supported]
        return _norm(mobo_key) in norm_supported
    if isinstance(supported, str) and supported.strip():
        case_key = supported.strip().upper().replace("MICRO ATX", "MICRO-ATX").replace("MINI ITX", "MINI-ITX")
        if mobo_key in FORM_FACTOR_ORDER and case_key in FORM_FACTOR_ORDER:
            return FORM_FACTOR_ORDER[mobo_key] <= FORM_FACTOR_ORDER[case_key]
    return None


def check_compatibility(rows: list[dict]) -> tuple[list[str], list[str], int]:
    errors = []
    warnings = []

    by_cat: dict[str, list[dict]] = {}
    for r in rows:
        if r.get("specs"):
            by_cat.setdefault(r["category"], []).append(r["specs"])

    cpu = by_cat.get("CPU", [None])[0]
    mobo = by_cat.get("Motherboard", [None])[0]
    rams = by_cat.get("RAM", [])
    gpus = by_cat.get("GPU", [])
    storages = by_cat.get("Storage", [])
    case = by_cat.get("Case", [None])[0]
    psu = by_cat.get("PSU", [None])[0]
    cooler = by_cat.get("Cooler", [None])[0]

    # 1. CPU <-> Motherboard Socket
    if cpu and mobo:
        cpu_sock = _norm(cpu.get("socket"))
        mobo_sock = _norm(mobo.get("socket"))
        if cpu_sock and mobo_sock and cpu_sock != mobo_sock:
            errors.append(f"Socket mismatch: CPU ({cpu.get('socket')}) vs Motherboard ({mobo.get('socket')}).")

    # 2. RAM <-> Motherboard Memory Type & Slot Count
    if rams and mobo:
        mobo_ram = _get_mobo_ram_type(mobo)
        total_sticks = 0
        for ram in rams:
            ram_type = str(ram.get("ram_type") or ram.get("type") or "").upper()
            if ram_type and mobo_ram and _norm(ram_type) != _norm(mobo_ram):
                errors.append(f"Memory mismatch: RAM ({ram_type}) vs Motherboard ({mobo_ram}).")
            total_sticks += _get_ram_modules(ram)

        mobo_slots = _get_mobo_ram_slots(mobo)
        if mobo_slots and total_sticks > mobo_slots:
            errors.append(f"RAM sticks ({total_sticks}) exceed Motherboard DIMM slots ({mobo_slots}).")

    # 3. Motherboard Form Factor <-> Case
    if mobo and case:
        mobo_ff = str(mobo.get("form_factor") or "")
        fits = _case_supports_mobo(case, mobo_ff)
        if fits is False:
            errors.append(f"Case does not support {mobo_ff} motherboards.")

    # 4. GPU Length <-> Case & Dual-GPU PCIe Checks
    if gpus and case:
        max_len = case.get("max_video_card_length")
        if isinstance(max_len, (int, float)):
            for gpu in gpus:
                gpu_len = gpu.get("length")
                if isinstance(gpu_len, (int, float)):
                    if gpu_len > max_len:
                        errors.append(f"GPU ({gpu_len}mm) exceeds Case max length ({max_len}mm).")
                    elif max_len - gpu_len <= 10:
                        warnings.append(f"Tight GPU clearance: {max_len - gpu_len}mm spare.")

    if len(gpus) > 1:
        if mobo:
            x16_slots = _get_mobo_pcie_x16_slots(mobo)
            if x16_slots is not None and len(gpus) > x16_slots:
                errors.append(f"Dual/Multi-GPU: {len(gpus)} GPUs selected, but Motherboard only lists {x16_slots} PCIe x16 slot(s).")
        warnings.append(f"Multi-GPU ({len(gpus)} GPUs): Verify physical slot spacing, PCIe lane bandwidth, and PSU cables.")

    # 5. CPU Cooler Height <-> Case & Socket Support
    if cooler and case:
        cooler_h = cooler.get("height")
        max_h = case.get("max_cpu_cooler_height")
        if isinstance(cooler_h, (int, float)) and isinstance(max_h, (int, float)):
            if cooler_h > max_h:
                errors.append(f"CPU Cooler ({cooler_h}mm) exceeds Case max height ({max_h}mm).")
            elif max_h - cooler_h <= 5:
                warnings.append(f"Tight cooler clearance: {max_h - cooler_h}mm spare.")

    if cooler and cpu:
        cpu_sock = _norm(cpu.get("socket"))
        sockets = cooler.get("cpu_sockets") or cooler.get("sockets")
        if cpu_sock and isinstance(sockets, list) and sockets:
            if cpu_sock not in [_norm(s) for s in sockets]:
                errors.append(f"CPU Cooler does not list support for {cpu.get('socket')}.")

    # 6. M.2 Drives <-> Motherboard M.2 Slots
    if storages and mobo:
        m2_count = sum(1 for s in storages if _is_m2_drive(s))
        mobo_m2 = _get_mobo_m2_slots(mobo)
        if mobo_m2 is not None and m2_count > mobo_m2:
            errors.append(f"M.2 drives ({m2_count}) exceed Motherboard M.2 slots ({mobo_m2}).")

    # 7. Estimated Wattage & PSU Headroom
    cpu_tdp = (cpu.get("tdp") or 65) if cpu else 0
    gpu_tdp = sum((g.get("tdp") or 0) for g in gpus)
    storage_watts = len(storages) * 5
    base_system = 75
    est_wattage = int(cpu_tdp + gpu_tdp + storage_watts + base_system)

    if psu:
        psu_watts = psu.get("wattage") or 0
        if psu_watts and psu_watts < est_wattage:
            errors.append(f"PSU ({psu_watts}W) is below estimated load ({est_wattage}W).")
        elif psu_watts and psu_watts < int(est_wattage * 1.2):
            warnings.append(f"Low PSU headroom: {psu_watts}W PSU for ~{est_wattage}W load.")

    return errors, warnings, est_wattage


def is_part_compatible(category: str, candidate_specs: dict, current_rows: list[dict], target_row: dict) -> bool:
    simulated = []
    for r in current_rows:
        if r is target_row:
            simulated.append({"category": category, "specs": candidate_specs})
        else:
            simulated.append({"category": r["category"], "specs": r["specs"]})
    errors, _warnings, _watts = check_compatibility(simulated)
    return len(errors) == 0
