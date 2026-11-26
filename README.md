# GTA 6 Auto Clips — MVP

Aplicação web instalável (PWA) para enviar gameplay, analisar frames com visão de IA e exportar cortes verticais individuais + compilação.

## Importante
- A análise usa a API da OpenAI e requer `OPENAI_API_KEY` no servidor. O uso da API pode gerar custos.
- O processamento de vídeo usa FFmpeg no servidor. O celular funciona como interface; o vídeo é enviado para o servidor para processamento.
- O protótipo analisa frames amostrados, não cada quadro. Portanto pode deixar passar ações muito rápidas e os tempos dos cortes precisam ser revisados.
- Use vídeos que você tenha direito de editar e publicar.
- O recorte vertical é centralizado nesta versão; enquadramento inteligente e legendas ficam para uma próxima versão.

## Executar localmente
Requer Python 3.11+, FFmpeg e ffprobe instalados.

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
export OPENAI_API_KEY="sua-chave"  # Windows PowerShell: $env:OPENAI_API_KEY="sua-chave"
uvicorn app:app --host 0.0.0.0 --port 8000
```

Abra `http://localhost:8000`.

## Publicar
1. Envie esta pasta para um repositório privado no GitHub.
2. Crie um serviço Docker no Render usando o `Dockerfile`.
3. Configure `OPENAI_API_KEY` nas variáveis secretas do serviço.
4. Após publicar, abra o endereço HTTPS no Chrome do Android.
5. Menu ⋮ > Adicionar à tela inicial.

Não coloque a chave da API no JavaScript, HTML ou repositório.

## Próximas melhorias
- Detecção mais precisa de começo/fim de ação.
- Pré-visualização e aprovação de cada corte.
- Enquadramento vertical inteligente.
- Legendas automáticas e presets TikTok/Reels/Shorts.
- Armazenamento temporário com limpeza automática e limites de upload.
