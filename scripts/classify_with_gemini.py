#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""
AI Wallpaper Classifier using Google Gemini Flash (3.8 / 3.5 / 2.5 / latest).
Analyzes wallpaper thumbnails to determine:
- Accurate character/scene/subject title
- Semantic category (anime, games, nature, space, cars, city, animals, oled, minimal, abstract, cyberpunk, fantasy)
- Rich search terms and tags in Portuguese & English for instant search in the launcher
- Primary dominant color hex
"""

import os
import sys
import json
import base64
import time
import io
import re
import urllib.request
import urllib.error
from typing import Dict, Any, List, Optional, Tuple

try:
    from PIL import Image
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATALOG_PATH = os.path.join(BASE_DIR, "wallpapers", "catalog.json")
THUMB_DIR = os.path.join(BASE_DIR, "wallpapers", "thumbnails")
NOTIFICATION_PATH = os.path.join(BASE_DIR, "wallpapers", "notification.json")

STANDARD_CATEGORIES = [
    {"id": "all", "label": "Todos"},
    {"id": "live", "label": "Live Wallpapers"},
    {"id": "anime", "label": "Anime"},
    {"id": "games", "label": "Jogos"},
    {"id": "nature", "label": "Natureza"},
    {"id": "space", "label": "Espaço"},
    {"id": "cars", "label": "Carros"},
    {"id": "city", "label": "Cidades"},
    {"id": "animals", "label": "Animais"},
    {"id": "oled", "label": "OLED"},
    {"id": "minimal", "label": "Minimalista"},
    {"id": "abstract", "label": "Abstrato"},
    {"id": "cyberpunk", "label": "Cyberpunk"},
    {"id": "fantasy", "label": "Fantasia"},
]

PREFERRED_MODELS = [
    "gemini-3.8-flash",
    "gemini-3.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash",
    "gemini-1.5-flash",
    "gemini-flash-latest",
]

PROMPT = """Você é um especialista em classificação, catalogação visual e curadoria de papéis de parede mobile para o aplicativo Android Wallpapers FOSS.
Analise detalhadamente a imagem fornecida e retorne APENAS um JSON válido no seguinte formato:

{
  "name": "Nome descritivo preciso do que aparece na imagem SEMPRE EM PORTUGUÊS (ex: 'Goku Super Saiyajin', 'Porsche 911 GT3 RS na Garagem', 'Pôr do Sol na Praia', 'Cidade Futurista Cyberpunk', 'Nebulosa de Órion')",
  "category": "Uma das opções exatas: anime, games, nature, space, cars, city, animals, oled, minimal, abstract, cyberpunk, fantasy",
  "primary_color": "#HEX (cor dominante e marcante da imagem)",
  "tags": [
    "5 a 8 tags principais curtas e relevantes em inglês e português, ex: anime, goku, dragon ball, dark, 4k"
  ],
  "search_terms": [
    "8 a 15 palavras-chave e termos de pesquisa em português e inglês detalhando os elementos visuais exatos que aparecem na imagem, personagens, cores, objetos, ambiente, etc."
  ]
}

Regras obrigatórias:
1. IDIOMA DO TÍTULO ('name') - OBRIGATÓRIO EM PORTUGUÊS DO BRASIL:
   - O campo 'name' (título do papel de parede) DEVE SEMPRE estar em português do Brasil.
   - NUNCA crie nem mantenha títulos em inglês como 'Dark Mountain at Night', 'Race Car', 'Breaking Wall', 'Girl in the Rain', 'Shadow Monarch', 'Cat in the Forest', 'Neon Waves', 'Dispersion Art', 'Fallen Angel with Sword', etc.
   - Sempre utilize o equivalente natural em português: 'Montanha Escura à Noite', 'Carro de Corrida', 'Quebrando a Parede', 'Garota na Chuva', 'Monarca das Sombras', 'Gato na Floresta', 'Ondas Neon', 'Arte de Dispersão', 'Anjo Caído com Espada'.
   - EXCEÇÃO ESTRITA PARA TERMOS ESPECÍFICOS EM INGLÊS: Mantenha palavras ou expressões em inglês SOMENTE quando forem termos específicos usados e adotados naturalmente no dia a dia no Brasil para a imagem em questão (estrangeirismos consagrados), como:
     * Conceitos e estilos: 'fast food', 'cyberpunk', 'pixel art', 'vaporwave', 'synthwave', 'setup', 'drift', 'lo-fi', 'streetwear', 'gaming', 'cosplay', 'render'.
     * Nomes próprios oficiais de marcas, modelos e personagens já consagrados internacionalmente pelo nome original: 'Porsche 911 GT3 RS', 'Mustang Shelby GT500', 'Spider-Man', 'Batman', 'Goku', 'Darth Vader', 'Iron Man'. Mesmo com nomes próprios, qualquer descrição ao redor deve estar em português (ex: 'Batman na Chuva', 'Porsche 911 GT3 RS na Estrada').
     * Personagens que possuem nomes brasileiros tradicionais consagrados no Brasil devem usar a versão brasileira (ex: 'Pernalonga' em vez de Bugs Bunny, 'Gaguinho' em vez de Porky Pig, 'Motoqueiro Fantasma' em vez de Ghost Rider).
2. Se a imagem contiver um personagem famoso de anime, mangá, quadrinho, filme ou jogo, identifique o personagem pelo nome exato no campo 'name' e adicione o anime/jogo nos search_terms e tags.
3. Se a imagem for predominantemente preta ou escura com alto contraste (ótima para telas AMOLED), inclua 'oled' e 'dark' nas tags e defina a categoria como 'oled' se não for anime/games/cars.
4. Seja detalhista nos search_terms para busca no launcher (ex: montanha, céu azul, neve, pico, nuvens, natureza, mountain, blue sky, clouds).
5. Se for fornecido um título atual cadastrado no catálogo e ele contiver partes em inglês que não sejam as exceções acima, TRADUZA-O e adapte-o para o português com base na imagem.
6. Responda SOMENTE o bloco JSON puro, sem formatação markdown ```json ou texto explicativo antes/depois.
"""

# English terms that should be translated into Portuguese when present in wallpaper titles
ENGLISH_WORDS_TO_TRANSLATE = {
    "wall", "breaking", "through", "race", "car", "sports", "dark", "light",
    "black", "blue", "red", "white", "yellow", "green", "purple", "pink", "orange",
    "art", "dispersion", "ink", "girl", "boy", "warrior", "knight", "sword",
    "throne", "monarch", "shadow", "cemetery", "motorcycle", "bike", "building",
    "silhouette", "sunset", "sunrise", "mountain", "mountains", "forest", "tree", "trees",
    "flower", "flowers", "rain", "rainy", "ocean", "sea", "river", "lake", "sky",
    "clouds", "cloud", "stars", "star", "space", "astronaut", "planet", "smoke", "fire",
    "water", "ice", "snow", "snowy", "eyes", "eye", "face", "skull", "castle",
    "grid", "hexagon", "waves", "wave", "circles", "circle", "spheres", "sphere",
    "saiyan", "titan", "monochrome", "legendary", "vintage", "golden", "aesthetic",
    "city", "street", "night", "moon", "sun", "abstract", "cat", "dog", "lion", "tiger",
    "bear", "wolf", "eagle", "dragon", "death", "life", "hero", "villain", "retro",
    "studio", "custom", "classic", "battle", "legend", "road", "alone", "lonely",
    "hoodie", "mask", "neon blue", "neon red", "neon green", "neon yellow",
    "blade", "flame", "flames", "darkness", "ghost", "rider", "bunny", "pig", "martian",
    "coyote", "realistic", "drawing", "painting", "view", "nature", "leaves", "leaf"
}

# English loanwords, acronyms, or proper names widely adopted in Brazil without translation
ACCEPTED_LOANWORDS = {
    "fast food", "cyberpunk", "pixel art", "vaporwave", "synthwave", "lo-fi", "lofi",
    "setup", "drift", "cosplay", "streetwear", "gamer", "gaming", "render",
    "oled", "amoled", "led", "hd", "4k", "3d", "gt", "rs", "gt3", "shelby", "v8", "v12",
    "spider-man", "spider man", "batman", "iron man", "superman", "x-men", "deadpool", "wolverine",
    "black myth", "goku black", "black clover", "black widow", "black panther",
    "dragon ball", "space needle", "empire state building", "playful cloud",
    "wile e. coyote", "muscle car", "off-road", "off road", "attack on titan",
    "thug life", "dark souls", "hollow knight", "ghost rider", "shadow monarch",
    "star wars", "new york", "los angeles", "batmobile", "sun wukong"
}


def is_english_title(title: str) -> bool:
    """Detect if title likely contains English words that should be translated to Portuguese."""
    if not title:
        return False
    t_lower = title.lower().strip()
    if t_lower.startswith("wallpaper #") or t_lower.startswith("live wallpaper #") or t_lower.startswith("papel de parede #"):
        return False

    # Mask accepted loanwords longest-first so compound proper nouns do not trigger translation
    for loanword in sorted(ACCEPTED_LOANWORDS, key=len, reverse=True):
        if loanword in t_lower:
            t_lower = t_lower.replace(loanword, " ")

    tokens = re.findall(r"[a-zA-Z]+", t_lower)
    for tok in tokens:
        if tok in ENGLISH_WORDS_TO_TRANSLATE:
            return True
    return False

_ACTIVE_MODEL_INDEX = 0
_CANDIDATE_MODELS: Optional[List[str]] = None


def get_candidate_models(api_key: str) -> List[str]:
    """Query official Google AI Studio models endpoint to pick the active Flash models in priority order."""
    global _CANDIDATE_MODELS
    if _CANDIDATE_MODELS is not None:
        return _CANDIDATE_MODELS

    candidates: List[str] = []
    try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}"
        req = urllib.request.Request(url, headers={"User-Agent": "ViagaraClassifier/2.0"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        available = [
            m["name"].replace("models/", "")
            for m in data.get("models", [])
            if "generateContent" in m.get("supportedGenerationMethods", [])
        ]

        # Prioritize according to our preferred models list
        for pref in PREFERRED_MODELS:
            if pref in available:
                candidates.append(pref)

        # Append any other flash models found
        for m in available:
            m_lower = m.lower()
            if "flash" in m_lower and "omni" not in m_lower and "audio" not in m_lower and "live" not in m_lower and m not in candidates:
                candidates.append(m)

        if candidates:
            print(f"[Gemini] Candidate models discovered from API: {', '.join(candidates)}")
            _CANDIDATE_MODELS = candidates
            return _CANDIDATE_MODELS
    except Exception as e:
        print(f"[Gemini] Notice: Could not list models dynamically: {e}")

    # Fallback to preferred models list
    _CANDIDATE_MODELS = list(PREFERRED_MODELS)
    return _CANDIDATE_MODELS


def prepare_image(image_bytes: bytes, max_dim: int = 512) -> Tuple[str, str]:
    """
    Optimizes thumbnail size to max 512px to minimize visual token consumption (only ~258 tokens per call).
    Returns (base64_encoded_str, mime_type).
    """
    if HAS_PIL:
        try:
            bio = io.BytesIO(image_bytes)
            with Image.open(bio) as img:
                img = img.convert("RGB")
                w, h = img.size
                if max(w, h) > max_dim:
                    scale = max_dim / float(max(w, h))
                    new_w = max(1, int(w * scale))
                    new_h = max(1, int(h * scale))
                    img = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
                out_io = io.BytesIO()
                img.save(out_io, format="JPEG", quality=85)
                return base64.b64encode(out_io.getvalue()).decode("utf-8"), "image/jpeg"
        except Exception as e:
            print(f"[Image] Resize fallback: {e}")

    # Fallback if PIL fails or isn't available
    return base64.b64encode(image_bytes).decode("utf-8"), "image/webp"


def clean_json_response(text: str) -> Optional[Dict[str, Any]]:
    """Clean markdown code fences and extract valid JSON."""
    clean = text.strip()
    if clean.startswith("```json"):
        clean = clean[7:]
    elif clean.startswith("```"):
        clean = clean[3:]
    if clean.endswith("```"):
        clean = clean[:-3]
    clean = clean.strip()

    try:
        return json.loads(clean)
    except Exception:
        # Regex search for first outer {...}
        match = re.search(r"\{.*\}", clean, re.DOTALL)
        if match:
            try:
                return json.loads(match.group(0))
            except Exception:
                pass
    return None


def fetch_image_bytes(item: Dict[str, Any]) -> Optional[bytes]:
    """Retrieve image bytes either from local disk or by downloading the thumbnail URL."""
    item_id = item["id"]

    # 1. Check local thumbnail
    for ext in (".webp", ".jpg", ".jpeg", ".png"):
        local_path = os.path.join(THUMB_DIR, f"{item_id}{ext}")
        if os.path.exists(local_path):
            try:
                with open(local_path, "rb") as f:
                    return f.read()
            except Exception:
                pass

    # 2. Download from thumbnail_url or full_url
    url = item.get("thumbnail_url") or item.get("full_url")
    if url:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "ViagaraClassifier/2.0"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                return resp.read()
        except Exception as e:
            print(f"[Image] Failed to download {url}: {e}")

    return None


def analyze_image_with_gemini(
    image_bytes: bytes,
    api_key: str,
    current_title: Optional[str] = None,
    max_retries: int = 2
) -> Optional[Dict[str, Any]]:
    """Call Google Gemini Flash with automatic model fallback and rate limiting backoff."""
    global _ACTIVE_MODEL_INDEX
    candidates = get_candidate_models(api_key)

    b64_img, mime_type = prepare_image(image_bytes)

    prompt_text = PROMPT
    if current_title and current_title.strip():
        prompt_text += (
            f"\n\nTítulo atual cadastrado deste wallpaper: \"{current_title.strip()}\".\n"
            f"Se este título contiver palavras em inglês (exceto termos aceitos no Brasil como 'fast food', marcas, modelos ou nomes próprios), "
            f"TRADUZA-O e adapte-o para o português do Brasil no campo 'name'."
        )

    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt_text},
                    {
                        "inline_data": {
                            "mime_type": mime_type,
                            "data": b64_img,
                        }
                    },
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0.2,
            "response_mime_type": "application/json",
        },
    }

    # Attempt with current active model, falling back through candidates on 404/400
    while _ACTIVE_MODEL_INDEX < len(candidates):
        model_name = candidates[_ACTIVE_MODEL_INDEX]
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}"

        for attempt in range(max_retries):
            try:
                req = urllib.request.Request(
                    url,
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=30) as resp:
                    resp_data = json.loads(resp.read().decode("utf-8"))

                candidates_list = resp_data.get("candidates", [])
                if not candidates_list:
                    return None

                parts = candidates_list[0].get("content", {}).get("parts", [])
                if not parts:
                    return None

                raw_text = parts[0].get("text", "")
                result = clean_json_response(raw_text)
                if result:
                    return result
            except urllib.error.HTTPError as e:
                # If model is not found or unsupported, rotate to next candidate
                if e.code in (404, 400):
                    print(f"[Gemini] Model '{model_name}' returned HTTP {e.code}. Trying next candidate...")
                    _ACTIVE_MODEL_INDEX += 1
                    break  # Break inner retry loop to try next model
                elif e.code == 429:
                    wait_sec = 8 * (attempt + 1)
                    print(f"[Gemini] Rate limit 429 on '{model_name}'. Waiting {wait_sec}s before retry...")
                    time.sleep(wait_sec)
                else:
                    err_msg = e.read().decode("utf-8", errors="ignore")
                    print(f"[Gemini] HTTP {e.code} ({model_name}): {err_msg[:120]}")
                    time.sleep(2)
            except Exception as e:
                print(f"[Gemini] Request error ({model_name}): {e}")
                time.sleep(2)

        else:
            # If all retries for this model failed on non-404, try next candidate
            _ACTIVE_MODEL_INDEX += 1

    return None


def translate_title_with_gemini(title: str, api_key: str) -> Optional[str]:
    """Translate an English wallpaper title to Brazilian Portuguese using Gemini text API."""
    if not title or not api_key:
        return None

    prompt = f"""Você é um especialista em localização e tradução para português do Brasil do aplicativo Wallpapers FOSS.
Traduza o seguinte título de papel de parede para português do Brasil:
"{title}"

Regras obrigatórias:
1. Retorne APENAS o título traduzido em português, sem aspas, explicações ou pontuações extras.
2. Mantenha em inglês SOMENTE palavras específicas comumente usadas no Brasil sem tradução (estrangeirismos consagrados como 'fast food', 'cyberpunk', 'pixel art', 'setup', 'drift', 'vaporwave') ou nomes próprios de marcas, modelos e personagens consagrados (ex: 'Porsche 911 GT3 RS', 'Spider-Man', 'Batman', 'Goku').
3. Termos como 'Race Car', 'Breaking Wall', 'Shadow Monarch', 'Throne', 'Dark', 'Art', 'Dispersion', 'Night', 'City', 'Knight', 'Warrior', etc. DEVEM ser traduzidos para o português ('Carro de Corrida', 'Quebrando a Parede', 'Monarca das Sombras', 'Trono', 'Sombrio'/'Escuro', 'Arte', 'Dispersão', 'Noite', 'Cidade', 'Cavaleiro', 'Guerreiro').
4. Nomes de personagens com versões consagradas no Brasil devem usar o nome brasileiro (ex: 'Ghost Rider' -> 'Motoqueiro Fantasma', 'Bugs Bunny' -> 'Pernalonga', 'Porky Pig' -> 'Gaguinho')."""

    candidates = get_candidate_models(api_key)
    for model_name in candidates:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}"
            payload = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.1},
            }
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", "User-Agent": "ViagaraClassifier/2.0"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
                if text:
                    clean_text = text.strip('"\' \n\r')
                    return clean_text
        except Exception as e:
            print(f"[Gemini Translate] Model {model_name} failed: {e}")
            continue

    return None


def generate_dynamic_notification(
    classified_items: List[Dict[str, Any]],
    api_key: str
) -> Dict[str, Any]:
    """
    Asks Google Gemini to generate a short, vibrant, and engaging mobile push notification
    highlighting the newest wallpapers added (e.g. superhero, anime, oled, nature, etc.).
    Falls back to a standard payload if Gemini is unavailable or errors out.
    """
    now_ms = int(time.time() * 1000)
    notif_id = f"notif_{int(time.time())}"
    item_ids = [it["id"] for it in classified_items]
    total_count = len(classified_items)

    if not api_key or not classified_items:
        return {
            "id": notif_id,
            "title": None,
            "message": None,
            "count": total_count,
            "wallpaper_ids": item_ids,
            "timestamp": now_ms,
            "generated_by": "fallback",
        }

    summaries = []
    for it in classified_items[:10]:
        name = it.get("name", "Wallpaper")
        cat = it.get("category", "")
        tags = ", ".join(it.get("tags", [])[:3])
        summaries.append(f"- {name} (Categoria: {cat}; Tags: {tags})")
    items_text = "\n".join(summaries)

    notif_prompt = f"""Você é o redator do aplicativo Android Wallpapers FOSS.
Acabamos de adicionar {total_count} novos papéis de parede para celular:
{items_text}

Crie uma notificação para o usuário anunciando esses novos wallpapers.
A notificação DEVE ser extremamente curta, animada, chamativa e em português (Brasil).
Destaque o personagem mais famoso, o tema principal ou a característica mais marcante (ex: AMOLED/OLED, Anime, Marvel, Carros).

Exemplos de formato esperado:
Exemplo 1:
{{"title": "Homem-Aranha em destaque!", "message": "{total_count} novas imagens do amigão da vizinhança"}}

Exemplo 2:
{{"title": "Novidades OLED na área!", "message": "{total_count} novos fundos pretos para sua tela AMOLED"}}

Exemplo 3:
{{"title": "Novo drop de Anime & Games!", "message": "Confira {total_count} wallpapers épicos adicionados"}}

Regras:
1. 'title' DEVE ter no máximo 35 caracteres.
2. 'message' DEVE ter no máximo 60 caracteres.
3. Retorne APENAS o JSON puro com 'title' e 'message', sem formatação markdown.
"""

    candidates = get_candidate_models(api_key)
    for model_name in candidates:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}"
            payload = {
                "contents": [{"parts": [{"text": notif_prompt}]}],
                "generationConfig": {
                    "temperature": 0.7,
                    "response_mime_type": "application/json",
                },
            }
            req_data = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(
                url,
                data=req_data,
                headers={"Content-Type": "application/json", "User-Agent": "ViagaraClassifier/2.0"},
            )
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                text = data["candidates"][0]["content"]["parts"][0]["text"]
                parsed = clean_json_response(text)
                if parsed and parsed.get("title") and parsed.get("message"):
                    title = parsed["title"].strip()
                    message = parsed["message"].strip()
                    if len(title) > 40:
                        title = title[:37] + "..."
                    if len(message) > 70:
                        message = message[:67] + "..."
                    print(f"[Gemini Notification] Gerada com sucesso: \"{title}\" - \"{message}\"")
                    return {
                        "id": notif_id,
                        "title": title,
                        "message": message,
                        "count": total_count,
                        "wallpaper_ids": item_ids,
                        "timestamp": now_ms,
                        "generated_by": "gemini",
                    }
        except Exception as e:
            print(f"[Gemini Notification] Erro ao gerar com modelo {model_name}: {e}")
            continue

    print(f"[Gemini Notification] Usando fallback nativo para {total_count} papéis de parede.")
    return {
        "id": notif_id,
        "title": None,
        "message": None,
        "count": total_count,
        "wallpaper_ids": item_ids,
        "timestamp": now_ms,
        "generated_by": "fallback",
    }


def save_notification(notification: Dict[str, Any], catalog: Dict[str, Any]):
    """Saves notification to catalog.json and wallpapers/notification.json."""
    catalog["latest_notification"] = notification
    with open(CATALOG_PATH, "w", encoding="utf-8") as f:
        json.dump(catalog, f, indent=2, ensure_ascii=False)
        f.write("\n")
    try:
        with open(NOTIFICATION_PATH, "w", encoding="utf-8") as f:
            json.dump(notification, f, indent=2, ensure_ascii=False)
            f.write("\n")
        print(f"[Notification] Salva com sucesso em {NOTIFICATION_PATH}")
    except Exception as e:
        print(f"[Notification] Warning: Could not save {NOTIFICATION_PATH}: {e}")


def should_skip_classification(item: Dict[str, Any]) -> bool:
    """Check if item is already properly classified."""
    if item.get("classified_by") == "manual" or item.get("custom_classified") is True:
        return True

    name = item.get("name", "")
    is_generic = (
        name.startswith("Wallpaper #")
        or name.startswith("Live Wallpaper #")
        or name.startswith("Papel de Parede #")
    )
    is_generic_cat = item.get("category", "") in ("images", "unknown", "")

    # Items with English titles should be curated to Portuguese once unless already reviewed
    if item.get("classified_by") == "gemini" and not is_generic and not is_generic_cat:
        if item.get("pt_title_reviewed") or not is_english_title(name):
            return True
        return False

    if is_english_title(name):
        return False

    # Simple AI items should be upgraded by Gemini
    if item.get("classified_by") == "simple_ai":
        return False

    # If it has rich search terms and is not generic
    search_terms = item.get("search_terms")
    if search_terms and len(search_terms) > 3 and not is_generic and not is_generic_cat:
        return True

    return False


def main():
    if not GEMINI_API_KEY:
        print("Error: GEMINI_API_KEY environment variable is not set.")
        sys.exit(1)

    if not os.path.exists(CATALOG_PATH):
        print(f"Error: {CATALOG_PATH} not found.")
        sys.exit(1)

    with open(CATALOG_PATH, "r", encoding="utf-8") as f:
        catalog = json.load(f)

    wallpapers = catalog.get("wallpapers", [])
    print(f"Loaded {len(wallpapers)} wallpapers from catalog.")

    # Consume newly added IDs from upstream sync/issue scripts so notifications reflect real new drops
    new_ids_file = os.path.join(BASE_DIR, "wallpapers", ".newly_added_ids.json")
    newly_added_ids_list: List[str] = []
    if os.path.exists(new_ids_file):
        try:
            with open(new_ids_file, "r", encoding="utf-8") as f:
                loaded_ids = json.load(f)
            if isinstance(loaded_ids, list):
                newly_added_ids_list = [str(x) for x in loaded_ids]
            os.remove(new_ids_file)
            print(f"Loaded {len(newly_added_ids_list)} newly added wallpaper IDs from upstream sync.")
        except Exception as e:
            print(f"Notice: Could not read .newly_added_ids.json: {e}")
    newly_added_ids_set = set(newly_added_ids_list)

    existing_cat_ids = {c["id"] for c in STANDARD_CATEGORIES}
    categories_dict = {c["id"]: c for c in STANDARD_CATEGORIES}

    MAX_PER_RUN = int(os.environ.get("MAX_CLASSIFY_PER_RUN", "30"))
    updated_count = 0
    updated_items: List[Dict[str, Any]] = []
    consecutive_failures = 0

    def is_unclassified_drop(item: Dict[str, Any]) -> bool:
        name = item.get("name", "")
        cat = item.get("category", "")
        cb = item.get("classified_by")
        return (
            cb is None
            or cb in ("", "raw")
            or name.startswith("Wallpaper #")
            or name.startswith("Live Wallpaper #")
            or name.startswith("Papel de Parede #")
            or cat in ("images", "unknown", "")
        )

    # Sort candidates by priority:
    # 0: Unclassified or generic items (new drops from sync_telegram or issues)
    # 1: Existing items with English titles needing translation & curation
    # 2: Simple AI items to be upgraded
    # 3: Remaining items
    def get_candidate_priority(item: Dict[str, Any]) -> int:
        if item.get("id") in newly_added_ids_set or is_unclassified_drop(item):
            return 0
        if is_english_title(item.get("name", "")):
            return 1
        if item.get("classified_by") == "simple_ai":
            return 2
        return 3

    unfiltered_candidates = [w for w in wallpapers if not should_skip_classification(w)]
    candidates = sorted(unfiltered_candidates, key=get_candidate_priority)
    fresh_unclassified_ids = {w["id"] for w in unfiltered_candidates if is_unclassified_drop(w)}
    print(f"Wallpapers needing classification/curation: {len(candidates)} (batch limit: {MAX_PER_RUN})")

    if not candidates and not newly_added_ids_list:
        print("All wallpapers are already well-classified and curated in Portuguese. Nothing to do!")
        return

    for idx, item in enumerate(candidates[:MAX_PER_RUN]):
        item_id = item["id"]
        image_bytes = fetch_image_bytes(item)
        if not image_bytes:
            # If thumbnail cannot be downloaded but title is in English, translate title via text API fallback
            if is_english_title(item.get("name", "")):
                translated = translate_title_with_gemini(item["name"], GEMINI_API_KEY)
                if translated:
                    if translated != item["name"]:
                        print(f"[{updated_count+1}/{MAX_PER_RUN}] Translated English title via text API: '{item['name']}' -> '{translated}'")
                        item["name"] = translated
                        updated_count += 1
                        updated_items.append(item)
                    item["pt_title_reviewed"] = True
                    catalog["wallpapers"] = wallpapers
                    with open(CATALOG_PATH, "w", encoding="utf-8") as f:
                        json.dump(catalog, f, indent=2, ensure_ascii=False)
                        f.write("\n")
                    time.sleep(1.0)
                    continue
            print(f" -> Skipping {item_id}: could not load image bytes.")
            continue

        active_model = get_candidate_models(GEMINI_API_KEY)[min(_ACTIVE_MODEL_INDEX, len(get_candidate_models(GEMINI_API_KEY)) - 1)]
        print(f"[{updated_count+1}/{MAX_PER_RUN}] Classifying/Curating {item_id} with Gemini ({active_model})...")
        result = analyze_image_with_gemini(image_bytes, GEMINI_API_KEY, current_title=item.get("name"))

        if result:
            name = result.get("name", item["name"]).strip()
            cat = result.get("category", "abstract").lower().strip()
            color = result.get("primary_color", item.get("primary_color", "#121212"))
            search_terms = result.get("search_terms", [])
            tags = result.get("tags", search_terms[:5])

            is_video = item.get("type") == "video" or item.get("is_live", False)
            if is_video:
                assigned_cat = "live"
                if "live wallpaper" not in search_terms:
                    search_terms.insert(0, "live wallpaper")
            else:
                assigned_cat = cat

            item["name"] = name
            item["category"] = assigned_cat
            item["primary_color"] = color
            item["search_terms"] = search_terms
            item["tags"] = list(dict.fromkeys(tags))
            item["classified_by"] = "gemini"
            item["pt_title_reviewed"] = True

            if assigned_cat not in existing_cat_ids:
                label = assigned_cat.replace("_", " ").capitalize()
                categories_dict[assigned_cat] = {"id": assigned_cat, "label": label}
                existing_cat_ids.add(assigned_cat)

            updated_count += 1
            updated_items.append(item)
            print(f" -> '{name}' | Categoria: {assigned_cat} | Cor: {color} | Tags: {', '.join(item['tags'][:4])}")

            # Progressive save
            catalog["categories"] = list(categories_dict.values())
            catalog["wallpapers"] = wallpapers
            with open(CATALOG_PATH, "w", encoding="utf-8") as f:
                json.dump(catalog, f, indent=2, ensure_ascii=False)
                f.write("\n")

            consecutive_failures = 0
            time.sleep(3.5)
        else:
            # Fallback: if multimodal analysis failed but item has English title, try text translation
            if is_english_title(item.get("name", "")):
                translated = translate_title_with_gemini(item["name"], GEMINI_API_KEY)
                if translated:
                    if translated != item["name"]:
                        print(f" -> Text fallback translated title: '{item['name']}' -> '{translated}'")
                        item["name"] = translated
                        updated_count += 1
                        updated_items.append(item)
                    item["pt_title_reviewed"] = True
                    catalog["wallpapers"] = wallpapers
                    with open(CATALOG_PATH, "w", encoding="utf-8") as f:
                        json.dump(catalog, f, indent=2, ensure_ascii=False)
                        f.write("\n")
                    time.sleep(1.0)
                    continue

            print(f" -> Skipping {item_id} due to API error.")
            consecutive_failures += 1
            if consecutive_failures >= 3:
                print("Multiple consecutive API failures or quota exhaustion. Stopping batch gracefully.")
                break
            time.sleep(5.0)

    catalog["categories"] = list(categories_dict.values())
    catalog["wallpapers"] = wallpapers
    with open(CATALOG_PATH, "w", encoding="utf-8") as f:
        json.dump(catalog, f, indent=2, ensure_ascii=False)
        f.write("\n")

    # Build notification exclusively from newly added wallpapers (not old backlog re-classifications)
    by_id = {w["id"]: w for w in wallpapers}
    if newly_added_ids_list:
        notify_items = [by_id[wid] for wid in newly_added_ids_list if wid in by_id]
    else:
        notify_items = [it for it in updated_items if it["id"] in fresh_unclassified_ids]

    if notify_items:
        print(f"\n[Notification] Generating dynamic notification for {len(notify_items)} newly added wallpapers...")
        notif = generate_dynamic_notification(notify_items, GEMINI_API_KEY)
        save_notification(notif, catalog)
    elif updated_items:
        print(f"\n[Notification] Skipping notification update: {len(updated_items)} existing catalog items were updated without new wallpaper additions.")

    print(f"\nSuccessfully categorized {updated_count} wallpapers with Gemini Flash!")


if __name__ == "__main__":
    main()
