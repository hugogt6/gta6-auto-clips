import os, json, uuid, shutil, subprocess, base64, tempfile
from pathlib import Path
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from openai import OpenAI

BASE = Path(__file__).parent
WORK = Path(os.getenv("WORK_DIR", "/tmp/gta6_auto_clips"))
WORK.mkdir(parents=True, exist_ok=True)
app = FastAPI(title="GTA 6 Auto Clips")
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")

def run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode:
        raise RuntimeError(p.stderr[-2500:])
    return p.stdout.strip()

def ffprobe_duration(path):
    out = run(["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",str(path)])
    return float(out)

def extract_frames(video, folder, duration, max_frames=100):
    # Sample roughly every 2 seconds, capped to control cost and processing time.
    step = max(2.0, duration / max_frames)
    frames = []
    t = 0.0
    while t < duration and len(frames) < max_frames:
        target = folder / f"frame_{len(frames):04d}.jpg"
        run(["ffmpeg","-hide_banner","-loglevel","error","-ss",str(t),"-i",str(video),"-frames:v","1","-vf","scale=640:-2","-q:v","5","-y",str(target)])
        if target.exists() and target.stat().st_size:
            frames.append((t,target))
        t += step
    return frames

def ask_ai(frames, duration):
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        raise HTTPException(503, "O servidor ainda não foi configurado com uma chave de API de IA.")
    client = OpenAI(api_key=key)
    content = [{
        "type":"input_text",
        "text": (
            "Você é um editor de vídeos de gameplay GTA. Analise os frames em ordem cronológica. "
            "Cada imagem vem acompanhada do segundo aproximado do vídeo. Identifique sequências "
            "visualmente interessantes para cortes curtos: tiroteios, perseguições policiais, "
            "fugas, explosões, colisões, combates e momentos intensos. Não invente ação que não "
            "aparece. Agrupe frames próximos que pertençam à mesma sequência. "
            f"Duração total: {duration:.1f} segundos. "
            "Responda SOMENTE JSON válido no formato "
            '{"clips":[{"start":12.0,"end":42.0,"reason":"perseguição policial","score":9}]}. '
            "Use intervalos de 15 a 60 segundos quando houver material suficiente. "
            "Não ultrapasse a duração do vídeo. Máximo de 12 cortes. "
            "Se não houver ação clara, retorne clips vazio."
        )
    }]
    for sec, path in frames:
        data = base64.b64encode(path.read_bytes()).decode("ascii")
        content.append({"type":"input_text","text":f"Frame no segundo {sec:.1f}:"})
        content.append({"type":"input_image","image_url":f"data:image/jpeg;base64,{data}","detail":"low"})
    response = client.responses.create(
        model=os.getenv("OPENAI_MODEL","gpt-6.2-astra"),
        input=[{"role":"user","content":content}],
        max_output_tokens=2500
    )
    raw = response.output_text.strip()
    # Tolerate fenced JSON if the model returns it.
    raw = raw.replace("```json","").replace("```","").strip()
    return json.loads(raw).get("clips", [])

def render_clip(source, output, start, end):
    length = end - start
    # Scale to fill a 9:16 canvas and crop the sides; preserves original source.
    vf = "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920"
    run(["ffmpeg","-hide_banner","-loglevel","error","-ss",str(start),"-i",str(source),
         "-t",str(length),"-vf",vf,"-c:v","libx264","-preset","veryfast","-crf","23",
         "-c:a","aac","-b:a","128k","-movflags","+faststart","-y",str(output)])

@app.get("/", response_class=HTMLResponse)
def home():
    return (BASE / "static" / "index.html").read_text(encoding="utf-8")

@app.post("/api/process")
async def process(video: UploadFile = File(...), clip_min: int = Form(15), clip_max: int = Form(60)):
    if not video.filename or not video.filename.lower().endswith((".mp4",".mov",".mkv",".webm",".m4v")):
        raise HTTPException(400, "Envie um vídeo MP4, MOV, MKV ou WEBM.")
    if not (10 <= clip_min <= clip_max <= 90):
        raise HTTPException(400, "Duração inválida.")
    job = WORK / str(uuid.uuid4())
    job.mkdir()
    source = job / "source" / "video"
    source.parent.mkdir()
    try:
        size = 0
        with source.open("wb") as f:
            while chunk := await video.read(1024 * 1024):
                size += len(chunk)
                if size > 1024 * 1024 * 1024:
                    raise HTTPException(413, "Limite desta versão: 1 GB por vídeo.")
                f.write(chunk)
        duration = ffprobe_duration(source)
        if duration < clip_min:
            raise HTTPException(400, f"O vídeo precisa ter pelo menos {clip_min} segundos.")
        frames_dir = job / "frames"
        frames_dir.mkdir()
        frames = extract_frames(source, frames_dir, duration)
        clips = ask_ai(frames, duration)
        cleaned = []
        for c in clips:
            try:
                start, end = max(0.0,float(c["start"])), min(duration,float(c["end"]))
                if end-start < clip_min:
                    end = min(duration, start + clip_min)
                if end-start > clip_max:
                    end = start + clip_max
                if end-start >= clip_min and start < duration:
                    cleaned.append({"start":start,"end":end,"reason":str(c.get("reason","Momento de ação")),"score":int(c.get("score",5))})
            except (KeyError,ValueError,TypeError):
                continue
        if not cleaned:
            raise HTTPException(422, "A IA não encontrou sequências claras. Tente um vídeo com mais ação.")
        clips_dir = job / "clips"
        clips_dir.mkdir()
        rendered = []
        for i,c in enumerate(cleaned,1):
            out = clips_dir / f"corte_{i:02d}.mp4"
            render_clip(source,out,c["start"],c["end"])
            c["file"] = f"/api/download/{job.name}/corte_{i:02d}.mp4"
            rendered.append(c)
        # Create one compilation from the individual clips.
        concat = job / "concat.txt"
        concat.write_text("".join(f"file '{(clips_dir / f'corte_{i:02d}.mp4').as_posix()}'\n" for i in range(1,len(rendered)+1)))
        combined = job / "compilacao.mp4"
        run(["ffmpeg","-hide_banner","-loglevel","error","-f","concat","-safe","0","-i",str(concat),"-c","copy","-movflags","+faststart","-y",str(combined)])
        return {"job_id":job.name,"duration":duration,"clips":rendered,
                "combined":f"/api/download/{job.name}/compilacao.mp4"}
    except HTTPException:
        shutil.rmtree(job, ignore_errors=True)
        raise
    except Exception as e:
        shutil.rmtree(job, ignore_errors=True)
        raise HTTPException(500, f"Falha ao processar vídeo: {str(e)}")
    finally:
        await video.close()

@app.get("/api/download/{job_id}/{filename}")
def download(job_id: str, filename: str):
    if "/" in job_id or ".." in job_id or "/" in filename or ".." in filename:
        raise HTTPException(400,"Caminho inválido.")
    path = WORK / job_id / "clips" / filename
    if filename == "compilacao.mp4":
        path = WORK / job_id / filename
    if not path.exists():
        raise HTTPException(404,"Arquivo não encontrado.")
    return FileResponse(path, media_type="video/mp4", filename=filename)
