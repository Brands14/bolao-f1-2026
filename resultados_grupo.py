"""Resultados do GP prontos para o grupo do WhatsApp: três textos e a imagem do pódio.

Módulo sem Streamlit: recebe a matriz de pontos por GP (a mesma de analisar_temporada), os palpites e o
mapa de equipes, para que os números sejam exatamente os da aba Classificação.
"""
import io
from datetime import datetime

import pandas as pd

TITULOS_GP = {
    'Austrália': ('GP da Austrália', '🇦🇺', 'AU'), 'China': ('GP da China', '🇨🇳', 'CN'), 'Japão': ('GP do Japão', '🇯🇵', 'JP'),
    'Miami': ('GP de Miami', '🇺🇸', 'US'), 'Canadá': ('GP do Canadá', '🇨🇦', 'CA'), 'Mônaco': ('GP de Mônaco', '🇲🇨', 'MC'),
    'Espanha': ('GP da Espanha', '🇪🇸', 'ES'), 'Áustria': ('GP da Áustria', '🇦🇹', 'AT'), 'Reino Unido': ('GP do Reino Unido', '🇬🇧', 'GB'),
    'Bélgica': ('GP da Bélgica', '🇧🇪', 'BE'), 'Hungria': ('GP da Hungria', '🇭🇺', 'HU'), 'Holanda': ('GP da Holanda', '🇳🇱', 'NL'),
    'Itália': ('GP da Itália', '🇮🇹', 'IT'), 'Madrid': ('GP de Madrid', '🇪🇸', 'ES'), 'Azerbaijão': ('GP do Azerbaijão', '🇦🇿', 'AZ'),
    'Singapura': ('GP de Singapura', '🇸🇬', 'SG'), 'EUA (Austin)': ('GP dos EUA (Austin)', '🇺🇸', 'US'),
    'México': ('GP do México', '🇲🇽', 'MX'), 'Brasil': ('GP do Brasil', '🇧🇷', 'BR'), 'Las Vegas': ('GP de Las Vegas', '🇺🇸', 'US'),
    'Catar': ('GP do Catar', '🇶🇦', 'QA'), 'Abu Dhabi': ('GP de Abu Dhabi', '🇦🇪', 'AE'),
}
MEDALHAS = {1: '🥇', 2: '🥈', 3: '🥉'}
LINHA = '────────────────────'


def titulo_gp(gp):
    return TITULOS_GP.get(gp, (f'GP {gp}', '🏁', ''))


def _num(valor):
    return f'{int(round(valor)):,}'.replace(',', '.')


def _pos(posicao):
    return MEDALHAS.get(posicao, f'{posicao}º')


def _ranking(totais):
    """Posição de cada um (empate divide a posição, como na aba Classificação)."""
    return totais.rank(method='min', ascending=False).astype(int)


def resultado_do_gp(matriz, palpites, gp, equipe_por_usuario):
    """Quem palpitou no GP, do maior para o menor, com os pontos só daquele GP."""
    if gp not in matriz.index:
        return []
    enviaram = set(palpites.loc[palpites['GP'] == gp, 'Usuario']) if not palpites.empty else set()
    pontos = matriz.loc[gp]
    pontos = pontos[[n for n in pontos.index if n in enviaram or pontos[n] > 0]]
    if pontos.empty:
        return []
    posicoes = _ranking(pontos)
    linhas = [{'Usuario': n, 'Pontos': float(pontos[n]), 'Posição': int(posicoes[n]),
               'Equipe': equipe_por_usuario.get(n, 'Sem Equipe')} for n in pontos.index]
    return sorted(linhas, key=lambda r: (r['Posição'], r['Usuario']))


def classificacao_ate(matriz, gp, participantes):
    """Classificação geral somando até o GP (inclusive), com a variação de posições causada por ele."""
    ordem = list(matriz.index)
    ate = ordem[:ordem.index(gp) + 1]
    nomes = [n for n in participantes if n in matriz.columns]
    totais = matriz.loc[ate, nomes].sum()
    antes = matriz.loc[ate[:-1], nomes].sum() if len(ate) > 1 else None
    pos = _ranking(totais)
    pos_antes = _ranking(antes) if antes is not None else None
    linhas = [{'Usuario': n, 'Pontos': float(totais[n]), 'Posição': int(pos[n]), 'No GP': float(matriz.loc[gp, n]),
               'Variação': int(pos_antes[n] - pos[n]) if pos_antes is not None else 0} for n in nomes]
    return sorted(linhas, key=lambda r: (r['Posição'], r['Usuario']))


def classificacao_equipes(geral, equipe_por_usuario):
    equipes = {}
    for r in geral:
        equipe = equipe_por_usuario.get(r['Usuario'])
        if equipe:
            equipes.setdefault(equipe, []).append(r)
    totais = pd.Series({e: sum(m['Pontos'] for m in membros) for e, membros in equipes.items()}, dtype=float)
    if totais.empty:
        return []
    pos = _ranking(totais)
    linhas = [{'Equipe': e, 'Pontos': float(totais[e]), 'Posição': int(pos[e]),
               'Membros': sorted(equipes[e], key=lambda m: (-m['Pontos'], m['Usuario']))} for e in totais.index]
    return sorted(linhas, key=lambda r: (r['Posição'], r['Equipe']))


def quem_mais_subiu(geral, quantos=3):
    subiram = [r for r in geral if r['Variação'] > 0]
    return sorted(subiram, key=lambda r: (-r['Variação'], r['Posição']))[:quantos]


def _cabecalho(titulo, subtitulo):
    return f'🏎️ *F1 PALPITES — {titulo}*\n{subtitulo}\n{LINHA}\n'


def _rodape(agora):
    return f'{LINHA}\n_Gerado em {agora:%d/%m/%Y às %H:%M}_'


def texto_resultado_gp(gp, linhas, data_corrida=None, agora=None, rodada=None, total_rodadas=None):
    nome, bandeira, _ = titulo_gp(gp)
    agora = agora or datetime.now()
    etapa = f'Rodada {rodada}' + (f' de {total_rodadas}' if total_rodadas else '') if rodada else ''
    data = '📅 ' + ' · '.join(p for p in (f'{data_corrida:%d/%m/%Y}' if data_corrida else '', etapa) if p) if (data_corrida or etapa) else '📅 Resultado do fim de semana'
    corpo = '\n'.join(f'{_pos(r["Posição"])} *{r["Usuario"]}* — {_num(r["Pontos"])} pts\n      _{r["Equipe"]}_' for r in linhas)
    return (_cabecalho(f'{bandeira} {nome.upper()}', data) + '\n🏆 *RESULTADO DO GP*\n\n'
            + (corpo or 'Ninguém pontuou neste GP.') + '\n\n' + _rodape(agora))


def texto_classificacao_geral(gp, geral, agora=None, rodada=None):
    nome, bandeira, _ = titulo_gp(gp)
    agora = agora or datetime.now()
    def seta(v):
        return f' 🔼{v}' if v > 0 else (f' 🔻{abs(v)}' if v < 0 else '')
    corpo = '\n'.join(f'{_pos(r["Posição"])} *{r["Usuario"]}* — {_num(r["Pontos"])} pts{seta(r["Variação"])}' for r in geral)
    subiram = quem_mais_subiu(geral)
    extra = ''
    if subiram:
        extra = '\n\n🚀 *QUEM MAIS SUBIU*\n' + '\n'.join(
            f'{i}. {r["Usuario"]} — +{r["Variação"]} {"posição" if r["Variação"] == 1 else "posições"}' for i, r in enumerate(subiram, 1))
    sub = f'📅 Atualizada após o {bandeira} {nome}' + (f' · rodada {rodada}' if rodada else '')
    return _cabecalho('CLASSIFICAÇÃO GERAL', sub) + '\n' + corpo + extra + '\n\n' + _rodape(agora)


def texto_classificacao_equipes(gp, equipes, agora=None):
    nome, bandeira, _ = titulo_gp(gp)
    agora = agora or datetime.now()
    blocos = []
    for e in equipes:
        membros = '\n'.join(f'      • {m["Usuario"]} — {_num(m["Pontos"])} pts' for m in e['Membros'])
        blocos.append(f'{_pos(e["Posição"])} *{e["Equipe"]}* — {_num(e["Pontos"])} pts\n{membros}')
    return (_cabecalho('CLASSIFICAÇÃO DE EQUIPES', f'📅 Atualizada após o {bandeira} {nome}') + '\n'
            + '\n\n'.join(blocos) + f'\n\n_Total de equipes: {len(equipes)}_\n' + _rodape(agora))


# ---------- Imagem do pódio ----------

FONTES_NEGRITO = ('assets/fontes/negrito.ttf', '/usr/share/fonts/opentype/inter/InterDisplay-Bold.otf',
                  '/usr/share/fonts/opentype/inter/Inter-Bold.otf', '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
                  '/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf', 'DejaVuSans-Bold.ttf', 'arialbd.ttf')
FONTES_NORMAL = ('assets/fontes/normal.ttf', '/usr/share/fonts/opentype/inter/Inter-Regular.otf',
                 '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', '/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf',
                 'DejaVuSans.ttf', 'arial.ttf')
CORES_PODIO = {1: ((245, 196, 66), (92, 70, 14)), 2: ((196, 204, 216), (64, 70, 82)), 3: ((222, 124, 60), (96, 44, 16))}


def _fonte(tamanho, negrito=True):
    from PIL import ImageFont
    for caminho in (FONTES_NEGRITO if negrito else FONTES_NORMAL):
        try:
            return ImageFont.truetype(caminho, tamanho)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=tamanho)   # Pillow 10.1+: fonte embutida escalável
    except TypeError:
        return ImageFont.load_default()


def _foto_redonda(dados, diametro, nome, cor):
    from PIL import Image, ImageDraw, ImageOps
    foto = None
    if dados:
        try:
            foto = ImageOps.fit(Image.open(io.BytesIO(dados)).convert('RGB'), (diametro, diametro), Image.LANCZOS)
        except Exception:
            foto = None
    if foto is None:   # sem foto: iniciais, como no app
        foto = Image.new('RGB', (diametro, diametro), (41, 59, 88))
        d = ImageDraw.Draw(foto)
        iniciais = ''.join(p[0] for p in nome.split()[:2]).upper() or 'F1'
        f = _fonte(int(diametro * 0.36))
        d.text((diametro / 2, diametro / 2), iniciais, font=f, fill=(243, 246, 255), anchor='mm')
    mascara = Image.new('L', (diametro, diametro), 0)
    ImageDraw.Draw(mascara).ellipse((0, 0, diametro - 1, diametro - 1), fill=255)
    borda = 10
    total = diametro + 2 * borda
    saida = Image.new('RGBA', (total, total), (0, 0, 0, 0))
    ImageDraw.Draw(saida).ellipse((0, 0, total - 1, total - 1), fill=cor + (255,))
    saida.paste(foto, (borda, borda), mascara)
    return saida


def _quebrar(texto, fonte, largura, desenho):
    palavras, linhas, atual = texto.split(), [], ''
    for p in palavras:
        teste = f'{atual} {p}'.strip()
        if desenho.textlength(teste, font=fonte) <= largura or not atual:
            atual = teste
        else:
            linhas.append(atual)
            atual = p
    return (linhas + [atual])[:2]


def imagem_podio(gp, linhas, foto_bytes, rodada=None, total_rodadas=None, subiram=None, lider=None):
    """PNG 1080x1350 (formato retrato do WhatsApp/Instagram) com os três primeiros do GP."""
    from PIL import Image, ImageDraw
    W, H = 1080, 1350
    img = Image.new('RGB', (W, H), (11, 18, 32))
    d = ImageDraw.Draw(img)
    for y in range(H):   # fundo em degradê azul-noite, com brilho vermelho no topo
        t = y / H
        d.line([(0, y), (W, y)], fill=(int(11 + 30 * (1 - t) ** 3), int(18 + 4 * (1 - t)), int(32 + 14 * (1 - t))))
    d.rectangle((0, 0, W, 14), fill=(212, 47, 39))
    nome, _, codigo = titulo_gp(gp)
    d.text((W / 2, 70), 'BOLÃO F1 2026 · PÓDIO DOS PALPITEIROS', font=_fonte(30), fill=(255, 143, 136), anchor='mm')
    f_titulo = _fonte(76)
    largura_titulo = d.textlength(nome, font=f_titulo)
    selo = 0
    if codigo:
        f_selo = _fonte(30)
        selo = int(d.textlength(codigo, font=f_selo)) + 34
        x0 = (W - largura_titulo - selo - 22) / 2
        d.rounded_rectangle((x0, 118, x0 + selo, 170), radius=10, fill=(58, 42, 16), outline=(245, 196, 66), width=2)
        d.text((x0 + selo / 2, 144), codigo, font=f_selo, fill=(255, 210, 154), anchor='mm')
        d.text((x0 + selo + 22, 144), nome, font=f_titulo, fill=(238, 242, 248), anchor='lm')
    else:
        d.text((W / 2, 144), nome, font=f_titulo, fill=(238, 242, 248), anchor='mm')
    if rodada:
        d.text((W / 2, 210), f'Rodada {rodada}' + (f' de {total_rodadas}' if total_rodadas else '') + ' · os 3 melhores do GP',
               font=_fonte(30, False), fill=(169, 180, 198), anchor='mm')

    top = [r for r in linhas if r['Posição'] <= 3][:3]
    lugares = {1: (W / 2, 330, 300), 2: (W / 2 - 330, 420, 220), 3: (W / 2 + 330, 470, 180)}   # centro x, topo da foto, altura do bloco
    base = 960
    # Em empate cada um ainda ganha seu degrau, mas o número no bloco mostra a posição real (ex.: dois "2").
    for posicao_visual, r in enumerate(top, 1):
        cx, topo, _ = lugares[posicao_visual]
        cor, escura = CORES_PODIO[min(r['Posição'], 3)]
        diametro = 230 if posicao_visual == 1 else 180
        foto = _foto_redonda(foto_bytes(r['Usuario']), diametro, r['Usuario'], cor)
        img.paste(foto, (int(cx - foto.width / 2), int(topo)), foto)
        y = topo + foto.height + 18
        f_nome = _fonte(40 if posicao_visual == 1 else 34)
        for linha in _quebrar(r['Usuario'], f_nome, 300, d):
            d.text((cx, y), linha, font=f_nome, fill=(238, 242, 248), anchor='ma')
            y += f_nome.size + 6
        d.text((cx, y + 4), f'{_num(r["Pontos"])} pts', font=_fonte(44 if posicao_visual == 1 else 36), fill=cor, anchor='ma')
        bloco_topo = y + 70
        largura_bloco = 300 if posicao_visual == 1 else 260
        d.rounded_rectangle((cx - largura_bloco / 2, bloco_topo, cx + largura_bloco / 2, base), radius=22, fill=escura, outline=cor, width=3)
        d.text((cx, bloco_topo + 26), str(r['Posição']), font=_fonte(120), fill=cor, anchor='ma')

    y = base + 36
    if subiram:
        d.text((90, y), 'QUEM MAIS SUBIU NA GERAL', font=_fonte(28), fill=(159, 227, 196))
        y += 50
        for r in subiram[:3]:
            d.text((90, y), r['Usuario'], font=_fonte(34, False), fill=(238, 242, 248))
            d.text((W - 90, y), f'+{r["Variação"]} {"posição" if r["Variação"] == 1 else "posições"}', font=_fonte(34), fill=(110, 214, 140), anchor='ra')
            y += 48
    if lider:
        d.rounded_rectangle((60, H - 104, W - 60, H - 36), radius=18, fill=(20, 31, 51), outline=(38, 54, 79), width=2)
        d.text((W / 2, H - 70), f'Líder do campeonato: {lider["Usuario"]} · {_num(lider["Pontos"])} pts',
               font=_fonte(32), fill=(238, 242, 248), anchor='mm')
    saida = io.BytesIO()
    img.save(saida, format='PNG', optimize=True)
    return saida.getvalue()
