import html
import re

# Relative performance scores (1 - 1000 scale, roughly 1080p gaming performance)
GPU_SCORES = {
    # NVIDIA RTX 50 / 40 / 30 / 20 / 16 / 10 / 900 / 700
    "5090": 1000, "5080": 840, "5070 TI": 720, "5070": 600, "5060 TI": 460, "5060": 390,
    "4090": 880, "4080 SUPER": 740, "4080": 720, "4070 TI SUPER": 630, "4070 TI": 580,
    "4070 SUPER": 540, "4070": 480, "4060 TI": 390, "4060": 330,
    "3090 TI": 640, "3090": 590, "3080 TI": 580, "3080": 530, "3070 TI": 440, "3070": 410,
    "3060 TI": 360, "3060": 290, "3050": 200,
    "2080 TI": 440, "2080 SUPER": 380, "2080": 360, "2070 SUPER": 340, "2070": 300,
    "2060 SUPER": 290, "2060": 250,
    "1660 TI": 220, "1660 SUPER": 215, "1660": 195, "1650 SUPER": 175, "1650": 135,
    "1080 TI": 340, "1080": 265, "1070 TI": 240, "1070": 220, "1060": 165, "1050 TI": 105, "1050": 85,
    "TITAN X": 230, "TITAN XP": 350, "980 TI": 225, "980": 170, "970": 145, "960": 95, "950": 75,
    "780 TI": 150, "780": 125, "770": 100, "760": 80, "750 TI": 65, "660": 60, "650": 45,
    # AMD RX 9000 / 7000 / 6000 / 5000 / Vega / 500 / 400 / 300 / 200
    "9070 XT": 690, "9070": 600, "9060 XT": 430, "9060": 350,
    "7900 XTX": 740, "7900 XT": 640, "7900 GRE": 560, "7800 XT": 510, "7700 XT": 440, "7600 XT": 340, "7600": 320,
    "6950 XT": 600, "6900 XT": 560, "6800 XT": 530, "6800": 460, "6750 XT": 400, "6700 XT": 385,
    "6650 XT": 320, "6600 XT": 305, "6600": 270, "6500 XT": 150, "6400": 115,
    "5700 XT": 310, "5700": 275, "5600 XT": 250, "5500 XT": 175,
    "VEGA 64": 255, "VEGA 56": 225, "590": 180, "580": 165, "570": 145, "560": 80, "480": 155, "470": 135,
    "390X": 155, "390": 145, "380": 100, "290X": 145, "290": 135, "280X": 105, "270X": 80,
    # Intel Arc
    "B580": 360, "B570": 310, "A770": 320, "A750": 300, "A580": 240, "A380": 120,
}

CPU_SCORES = {
    # AMD Ryzen
    "9800X3D": 1000, "9950X": 960, "9900X": 900, "9700X": 860, "9600X": 820,
    "7800X3D": 950, "7950X3D": 950, "7950X": 900, "7900X": 860, "7700X": 830, "7700": 800,
    "7600X": 780, "7600": 760, "7500X3D": 840, "7500F": 750,
    "5800X3D": 810, "5700X3D": 770, "5950X": 760, "5900X": 740, "5800X": 700, "5700X": 680,
    "5600X": 650, "5600": 635, "5500": 540,
    "3900X": 580, "3700X": 540, "3600X": 510, "3600": 495, "3300X": 460, "3100": 400,
    "2700X": 440, "2600X": 410, "2600": 395, "1700": 370, "1600": 340, "1200": 230,
    # Intel Core
    "14900K": 960, "14700K": 910, "14600K": 840, "14400": 680, "14100": 550,
    "13900K": 940, "13700K": 890, "13600K": 820, "13400": 660, "13100": 530,
    "12900K": 830, "12700K": 790, "12600K": 740, "12400": 630, "12100": 510,
    "11900K": 680, "11700K": 650, "11600K": 620, "11400": 560,
    "10900K": 660, "10700K": 620, "10600K": 570, "10400": 500, "10105": 410, "10100": 400,
    "9900K": 600, "9700K": 550, "9600K": 490, "9400": 440, "9100": 340,
    "8700K": 520, "8600K": 460, "8400": 420, "8100": 320,
    "7700K": 410, "7600K": 350, "7400": 310, "6700K": 390, "6600K": 330, "6500": 290,
    "4790K": 330, "4770": 300, "4690": 260, "4590": 250, "4460": 230, "3770": 260, "3570": 220, "2600K": 240, "2500K": 200,
    # Xeons & Older
    "E5-2699": 440, "E5-2690": 420, "E5-2680": 400, "E5-2670": 370, "E5-2667": 410,
    "E5-2650": 360, "E5-2640": 340, "E5-1650": 360, "FX-8350": 210, "FX-6300": 165,
}

# Pre-sort keys longest-first so "4070 TI SUPER" matches before "4070"
_GPU_KEYS = sorted(GPU_SCORES.keys(), key=len, reverse=True)
_CPU_KEYS = sorted(CPU_SCORES.keys(), key=len, reverse=True)


def score_gpu(text: str) -> int | None:
    if not text:
        return None
    up = text.upper()
    for key in _GPU_KEYS:
        if re.search(rf"(?<![A-Z0-9]){re.escape(key)}(?![A-Z0-9])", up):
            return GPU_SCORES[key]
    return None


def score_cpu(text: str) -> int | None:
    if not text:
        return None
    up = text.upper()
    for key in _CPU_KEYS:
        if re.search(rf"(?<![A-Z0-9]){re.escape(key)}(?![A-Z0-9])", up):
            return CPU_SCORES[key]
    # Generic fallback for Steam strings like "Intel Core i5" or "Quad-core"
    if "I9" in up or "RYZEN 9" in up:
        return 650
    if "I7" in up or "RYZEN 7" in up:
        return 480
    if "I5" in up or "RYZEN 5" in up:
        return 360
    if "I3" in up or "RYZEN 3" in up:
        return 260
    if "DUAL CORE" in up or "2 CORE" in up:
        return 150
    return None


def parse_steam_requirements(raw_html: str) -> dict:
    """Extracts cpu_score, gpu_score, ram_gb, and storage_gb from Steam HTML."""
    if not raw_html:
        return {"cpu": None, "gpu": None, "ram_gb": None, "storage_gb": None}

    text = re.sub(r"<br\s*/?>", "\n", raw_html, flags=re.I)
    text = re.sub(r"</?(li|p|div)[^>]*>", "\n", text, flags=re.I)
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))

    cpu_line = gpu_line = ram_line = storage_line = ""
    for line in text.splitlines():
        clean = line.strip()
        low = clean.lower()
        if not clean:
            continue
        if low.startswith("processor:") or "cpu:" in low:
            cpu_line += " " + clean
        elif low.startswith("graphics:") or "video card:" in low or "gpu:" in low:
            gpu_line += " " + clean
        elif low.startswith("memory:") or "ram:" in low:
            ram_line += " " + clean
        elif low.startswith("storage:") or "hard drive:" in low or "disk space:" in low:
            storage_line += " " + clean

    # Extract RAM GB
    ram_gb = None
    m = re.search(r"(\d+)\s*GB", ram_line or text, re.I)
    if m:
        ram_gb = int(m.group(1))
    else:
        m_mb = re.search(r"(\d{3,4})\s*MB\s*RAM", text, re.I)
        if m_mb:
            ram_gb = max(1, round(int(m_mb.group(1)) / 1024))

    # Extract Storage GB
    storage_gb = None
    m_st = re.search(r"(\d+)\s*GB", storage_line, re.I)
    if m_st:
        storage_gb = int(m_st.group(1))

    return {
        "cpu": score_cpu(cpu_line),
        "gpu": score_gpu(gpu_line),
        "ram_gb": ram_gb,
        "storage_gb": storage_gb,
    }


def evaluate_game(build: dict, min_req: dict, rec_req: dict) -> dict:
    """
    build: {"cpu_score": int, "gpu_score": int, "ram_gb": int}
    Returns: {"status": str, "fps": str, "note": str}
    """
    b_cpu = build.get("cpu_score") or 0
    b_gpu = build.get("gpu_score") or 0
    b_ram = build.get("ram_gb") or 0

    def check_tier(req: dict) -> list[str]:
        fails = []
        if req.get("gpu") and b_gpu < req["gpu"] * 0.90:
            fails.append("GPU")
        if req.get("cpu") and b_cpu < req["cpu"] * 0.85:
            fails.append("CPU")
        if req.get("ram_gb") and b_ram < req["ram_gb"]:
            fails.append(f"RAM ({req['ram_gb']}GB)")
        return fails

    if not any(min_req.values()) and not any(rec_req.values()):
        return {"status": "Unknown", "fps": "N/A", "note": "No PC specs listed on Steam"}

    min_fails = check_tier(min_req)
    rec_fails = check_tier(rec_req) if any(rec_req.values()) else min_fails

    if min_fails:
        status = "Below Min"
        note = "Short on: " + ", ".join(min_fails)
    elif rec_fails:
        status = "Minimum"
        note = "Below Rec: " + ", ".join(rec_fails)
    else:
        status = "Recommended"
        note = "Meets all specs"

    # Rough 1080p FPS estimate
    fps_str = "N/A"
    if b_gpu > 0:
        ref_gpu = rec_req.get("gpu") or (min_req.get("gpu") * 1.6 if min_req.get("gpu") else None)
        if ref_gpu:
            ratio = b_gpu / ref_gpu
            # Apply CPU bottleneck cap if CPU is noticeably weaker than recommended
            ref_cpu = rec_req.get("cpu") or min_req.get("cpu")
            if ref_cpu and b_cpu > 0:
                cpu_ratio = b_cpu / ref_cpu
                ratio = min(ratio, cpu_ratio * 1.15)

            est = int(60 * (ratio ** 0.85))
            if est >= 140:
                fps_str = "140+ FPS"
            elif est < 20:
                fps_str = "< 20 FPS"
            else:
                low = max(15, int(est * 0.85))
                high = int(est * 1.15)
                fps_str = f"~{low}-{high} FPS"
        elif status == "Recommended":
            fps_str = "60+ FPS"

    return {"status": status, "fps": fps_str, "note": note}
