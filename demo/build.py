"""Build the demo videos from demo/work/manifest.json: Windows TTS narration + ffmpeg.
Outputs demo/out/GrievanceIQ_demo_full.mp4 (every role, every feature) and GrievanceIQ_demo_3min.mp4 (submission cut), plus .srt files.
Run:  python -X utf8 demo/build.py
"""
import json, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "demo" / "work"; OUT = ROOT / "demo" / "out"; OUT.mkdir(parents=True, exist_ok=True)
M = json.load(open(WORK / "manifest.json", encoding="utf-8"))

SHORT = {  # frame name -> condensed narration for the ~3 minute cut
    "title": "GrievanceIQ, by Team Xlerate: AI decision support for electricity complaint desks. It recommends. People decide.",
    "problem": "Complaints are sorted by hand, so urgent safety cases wait, some reach the wrong office, and nobody knows early which will miss their deadline.",
    "how": "From intake details alone, it predicts the complaint type, the resolving office, the resolution time, deadline-breach risk, safety flags, repeats and suspected outages, each with plain reasons.",
    "roles": "Four roles use it. Officers work complaints. Supervisors approve corrections. Analysts have read-only insight. Administrators also see the audit log.",
    "o_result": "The officer enters the intake details and gets a recommendation: type, office, expected time with a range, deadline, breach risk and priority.",
    "o_explain": "Plain-language reasons come with every prediction, and an approval panel explains when a person must confirm.",
    "o_action": "The officer accepts or corrects it. Nothing changes automatically. Corrections go to a supervisor.",
    "s_safety": "Supervisors watch the safety queue. On validation, the safety flag catches about eighty-two percent of emergency complaints at an eight percent review load.",
    "s_review2": "They approve or reject corrections under a four-eyes rule, and only approved corrections are used for retraining.",
    "a_models": "Analysts see honest validation results. Type macro-F1 is zero point four seven against zero point three for the baseline, and routing is ninety-eight point six percent accurate.",
    "a_impact": "The cost calculator turns your own assumptions into savings, payback and cost per thousand complaints. None of those inputs is a measured result.",
    "d_audit": "Administrators also see the audit log: every login, prediction, correction and review. Data is masked, and the system runs on the utility's own servers.",
    "limits": "These are validation results, not hidden-test scores. The voltage sub-types are close to guesswork, and time savings need a pilot.",
    "outro": "GrievanceIQ: faster routing, safety cases seen first, humans in control. Thank you.",
}


def key(m):
    return Path(m["png"]).stem.split("_", 1)[1]


def tts(texts, folder):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "texts.json").write_text(json.dumps(texts, ensure_ascii=False), encoding="utf-8")
    ps = f"""Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$s.SelectVoice('Microsoft David Desktop'); $s.Rate = 0
$t = Get-Content -Raw -Encoding UTF8 '{folder / "texts.json"}' | ConvertFrom-Json
for ($i=0; $i -lt $t.Count; $i++) {{ $s.SetOutputToWaveFile('{folder}\\' + ('{{0:00}}' -f $i) + '.wav'); $s.Speak($t[$i]); $s.SetOutputToNull() }}
"""
    (folder / "tts.ps1").write_text(ps, encoding="utf-8")
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(folder / "tts.ps1")], check=True)


def dur(p):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)]).decode().strip())


def srt_time(t):
    h, r = divmod(t, 3600); m, s = divmod(r, 60)
    return f"{int(h):02d}:{int(m):02d}:{int(s):02d},{int((s % 1) * 1000):03d}"


def build(name, items):
    folder = WORK / f"audio_{name}"
    tts([t for _, t in items], folder)
    clips, srt, t0 = [], [], 0.0
    for i, (m, text) in enumerate(items):
        wav = folder / f"{i:02d}.wav"; d = dur(wav) + 0.9
        clip = WORK / f"clip_{name}_{i:02d}.mp4"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-framerate", "30", "-i", m["png"], "-i", str(wav),
                        "-filter_complex", "[1:a]adelay=350|350,apad=pad_dur=1[a]", "-map", "0:v", "-map", "[a]", "-t", f"{d:.2f}",
                        "-vf", "scale=1920:1080,format=yuv420p", "-c:v", "libx264", "-tune", "stillimage", "-r", "30", "-c:a", "aac", "-b:a", "160k", str(clip)], check=True)
        clips.append(clip)
        srt.append(f"{i + 1}\n{srt_time(t0 + 0.35)} --> {srt_time(t0 + d - 0.5)}\n{text}\n")
        t0 += d
    lst = WORK / f"concat_{name}.txt"
    lst.write_text("".join(f"file '{c.as_posix()}'\n" for c in clips), encoding="utf-8")
    sub = OUT / f"GrievanceIQ_demo_{name}.srt"; sub.write_text("\n".join(srt), encoding="utf-8")
    out = OUT / f"GrievanceIQ_demo_{name}.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(sub),
                    "-map", "0:v", "-map", "0:a", "-map", "1:0", "-c:v", "copy", "-c:a", "copy", "-c:s", "mov_text", "-metadata:s:s:0", "language=eng", str(out)], check=True)
    print(name, f"{t0 / 60:.1f} min", out)


if __name__ == "__main__":
    build("full", [(m, m["narration"]) for m in M])
    build("3min", [(m, SHORT[key(m)]) for m in M if key(m) in SHORT])
