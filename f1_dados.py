"""Dados da Fórmula 1 (OpenF1): consulta com limite de uso e transformações em DataFrames.

Este módulo não depende do Streamlit: dá para testá-lo e reutilizá-lo (por exemplo, em
rotinas agendadas) sem abrir o app.
"""
import json
import time
import urllib.error
import urllib.request
from collections import deque
from datetime import datetime
from threading import RLock
from urllib.parse import quote

import numpy as np
import pandas as pd
import pytz

fuso_br = pytz.timezone('America/Sao_Paulo')
OPENF1_API = 'https://api.openf1.org/v1'


COMPOSTOS_F1 = {'SOFT':'🔴 Macio', 'MEDIUM':'🟡 Médio', 'HARD':'⚪ Duro',
                'INTERMEDIATE':'🟢 Intermediário', 'WET':'🔵 Chuva',
                'UNKNOWN':'Não informado', 'TEST_UNKNOWN':'Teste / não informado'}


def tabela_pneus_f1(stints, pilotos_sessao):
    pilotos_por_numero = {str(p['driver_number']):p for p in pilotos_sessao}
    linhas = []
    for trecho in stints:
        if trecho.get('driver_number') is None:
            continue
        numero = str(trecho['driver_number'])
        piloto = pilotos_por_numero.get(numero, {})
        composto = COMPOSTOS_F1.get(str(trecho.get('compound') or '').upper(), 'Não informado')
        idade = trecho.get('tyre_age_at_start')
        linhas.append({'Nº':numero,
                       'Piloto':piloto.get('full_name') or piloto.get('broadcast_name') or f'Piloto #{numero}',
                       'Trecho':trecho.get('stint_number'), 'Pneu':composto,
                       'Volta inicial':trecho.get('lap_start'), 'Volta final':trecho.get('lap_end'),
                       'Uso anterior (voltas)':idade,
                       'Condição ao iniciar':'Novo' if idade == 0 else 'Usado' if isinstance(idade,(int,float)) and idade > 0 else 'Não informado'})
    colunas = ['Nº','Piloto','Trecho','Pneu','Volta inicial','Volta final','Uso anterior (voltas)','Condição ao iniciar']
    return pd.DataFrame(linhas, columns=colunas).sort_values(['Nº','Trecho'], kind='stable', na_position='last')


LIMITE_VOLTA_LENTA_F1 = 1.07   # voltas acima de 107% da melhor do piloto não entram no ritmo


MIN_VOLTAS_DEGRADACAO_F1 = 4   # mínimo de voltas válidas para estimar degradação


ORDEM_COMPOSTOS_F1 = list(COMPOSTOS_F1.values())


def _inteiro_f1(valor):
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def sem_voltas_finais_sem_tempo_f1(voltas):
    """Remove, de cada piloto, as voltas sem tempo depois da última volta cronometrada.

    O OpenF1 registra a volta de desaceleração após a bandeirada (e a volta interrompida de
    quem abandona) sem 'lap_duration'; elas não são voltas completadas. Voltas sem tempo no
    meio da sessão continuam na lista.
    """
    ultima_com_tempo = {}
    for v in voltas or []:
        d, n = _inteiro_f1(v.get('driver_number')), _inteiro_f1(v.get('lap_number'))
        if d is not None and n is not None and v.get('lap_duration'):
            ultima_com_tempo[d] = max(ultima_com_tempo.get(d, n), n)
    saida = []
    for v in voltas or []:
        d, n = _inteiro_f1(v.get('driver_number')), _inteiro_f1(v.get('lap_number'))
        if d in ultima_com_tempo and n is not None and n > ultima_com_tempo[d] and not v.get('lap_duration'):
            continue
        saida.append(v)
    return saida


def voltas_por_pneu_f1(stints, voltas=None, voltas_finais=None):
    """Uma linha por volta rodada, ligando cada volta ao pneu do trecho.

    stints/voltas: registros do OpenF1. voltas_finais: {nº do carro: voltas completadas},
    usado só quando o último trecho ainda não tem 'lap_end'. Sem 'voltas', as linhas
    existem (contagem de voltas por pneu), mas sem tempos.
    """
    voltas_finais = voltas_finais or {}
    registros, ultima_volta, ultimo_trecho = {}, {}, {}
    for v in sem_voltas_finais_sem_tempo_f1(voltas):
        d, n = _inteiro_f1(v.get('driver_number')), _inteiro_f1(v.get('lap_number'))
        if d is not None and n is not None:
            registros[(d, n)] = v
            ultima_volta[d] = max(ultima_volta.get(d, 0), n)
    for t in stints:
        d, n = _inteiro_f1(t.get('driver_number')), _inteiro_f1(t.get('stint_number'))
        if d is not None and n is not None:
            ultimo_trecho[d] = max(ultimo_trecho.get(d, n), n)
    linhas = []
    for t in stints:
        d, inicio = _inteiro_f1(t.get('driver_number')), _inteiro_f1(t.get('lap_start'))
        if d is None or inicio is None:
            continue
        numero = _inteiro_f1(t.get('stint_number'))
        fim = _inteiro_f1(t.get('lap_end'))
        if fim is None and numero == ultimo_trecho.get(d):
            fim = ultima_volta.get(d) or _inteiro_f1(voltas_finais.get(d))
        if fim is None or fim < inicio:
            continue
        composto = COMPOSTOS_F1.get(str(t.get('compound') or '').upper(), 'Não informado')
        entra_no_box = numero is not None and numero < ultimo_trecho.get(d, numero)
        for volta in range(inicio, fim + 1):
            r = registros.get((d, volta), {})
            tempo = r.get('lap_duration')
            linhas.append({'driver_number': d, 'Trecho': numero, 'Pneu': composto, 'Volta': volta,
                           'Tempo': tempo if isinstance(tempo, (int, float)) and tempo > 0 else None,
                           'Box': bool(r.get('is_pit_out_lap')) or (entra_no_box and volta == fim)})
    df = pd.DataFrame(linhas, columns=['driver_number', 'Trecho', 'Pneu', 'Volta', 'Tempo', 'Box'])
    df = df.drop_duplicates(['driver_number', 'Volta'], keep='last')
    df['Tempo'] = pd.to_numeric(df['Tempo'], errors='coerce')
    base = df['Tempo'].notna() & ~df['Box'].astype(bool) & (df['Volta'] > 1)
    melhor = df['Tempo'].where(base).groupby(df['driver_number']).transform('min')
    df['Válida'] = base & (df['Tempo'] <= melhor * LIMITE_VOLTA_LENTA_F1)
    return df.sort_values(['driver_number', 'Volta']).reset_index(drop=True)


def resumo_pneus_voltas_f1(voltas_pneu):
    """{nº do carro (str): '🟡 Médio 18 · ⚪ Duro 32'} na ordem em que os pneus foram usados."""
    resumo = {}
    for d, g in voltas_pneu.groupby('driver_number'):
        contagem = g.groupby('Pneu', sort=False)['Volta'].count()
        resumo[str(d)] = ' · '.join(f'{pneu} {n}' for pneu, n in contagem.items())
    return resumo


def _inclinacao_f1(x, y):
    dx = x - x.mean()
    return float((dx * (y - y.mean())).sum() / (dx ** 2).sum())


def tabela_desempenho_pneus_f1(voltas_pneu, pilotos_sessao, com_degradacao=True, ordem=None):
    """Piloto x pneu: voltas, melhor volta, ritmo médio/mediana e degradação (s/volta)."""
    colunas = ['Nº', 'Piloto', 'Pneu', 'Trechos', 'Voltas', 'Voltas válidas',
               'Melhor volta', 'Ritmo médio', 'Mediana', 'Degradação (s/volta)']
    pilotos_por_numero = {str(p['driver_number']): p for p in pilotos_sessao}
    posicao = {str(n): i for i, n in enumerate(ordem or [])}
    linhas = []
    for (d, pneu), g in voltas_pneu.groupby(['driver_number', 'Pneu'], sort=False):
        numero = str(d)
        ok = g[g['Válida']]
        degradacao = '—'
        if com_degradacao and len(ok) >= MIN_VOLTAS_DEGRADACAO_F1 and ok['Volta'].nunique() > 1:
            degradacao = f"{_inclinacao_f1(ok['Volta'], ok['Tempo']):+.3f}"
        piloto = pilotos_por_numero.get(numero, {})
        linhas.append({
            'Nº': numero,
            'Piloto': piloto.get('full_name') or piloto.get('broadcast_name') or f'Piloto #{numero}',
            'Pneu': pneu, 'Trechos': g['Trecho'].nunique(), 'Voltas': len(g), 'Voltas válidas': len(ok),
            'Melhor volta': tempo_sessao_f1(ok['Tempo'].min()) if len(ok) else '—',
            'Ritmo médio': tempo_sessao_f1(ok['Tempo'].mean()) if len(ok) else '—',
            'Mediana': tempo_sessao_f1(ok['Tempo'].median()) if len(ok) else '—',
            'Degradação (s/volta)': degradacao,
            '_o': (posicao.get(numero, 999), d, ORDEM_COMPOSTOS_F1.index(pneu) if pneu in ORDEM_COMPOSTOS_F1 else 99),
        })
    linhas.sort(key=lambda l: l['_o'])
    for l in linhas:
        del l['_o']
    return pd.DataFrame(linhas, columns=colunas)


def data_sessao_f1(registro):
    instante = datetime.fromisoformat(registro['date_start'].replace('Z', '+00:00'))
    return instante.astimezone(fuso_br)


def tempo_sessao_f1(valor, diferenca=False):
    if valor is None:
        return '—'
    if isinstance(valor, str):
        return valor
    if diferenca:
        return f'+{valor:.3f}' if valor else '—'
    minutos, milissegundos = divmod(round(valor * 1000), 60000)
    segundos, resto = divmod(milissegundos, 1000)
    return f'{minutos}:{segundos:02d}.{resto:03d}'


def tabela_sessao_openf1(resultados, pilotos_sessao, nome_sessao, pneus=None, resumo_voltas=None):
    pilotos_por_numero = {str(p['driver_number']): p for p in pilotos_sessao}
    classificacao = nome_sessao in ('Qualifying', 'Sprint Qualifying', 'Sprint Shootout')
    linhas = []
    for r in sorted(resultados, key=lambda r: int(r.get('position') or 999)):
        numero = str(r['driver_number'])
        piloto = pilotos_por_numero.get(numero, {})
        linha = {
            'Posição': str(r.get('position') or '—'),
            'Nº': numero,
            'Piloto': piloto.get('full_name') or piloto.get('broadcast_name') or f'Piloto #{numero}',
            'Equipe': piloto.get('team_name') or '—',
        }
        duracao = r.get('duration')
        if classificacao:
            fases = ('SQ1', 'SQ2', 'SQ3') if nome_sessao != 'Qualifying' else ('Q1', 'Q2', 'Q3')
            tempos = duracao if isinstance(duracao, list) else [duracao]
            for i, fase in enumerate(fases):
                linha[fase] = tempo_sessao_f1(tempos[i] if i < len(tempos) else None)
        else:
            coluna = 'Melhor volta' if nome_sessao.startswith('Practice') else 'Tempo total'
            linha[coluna] = tempo_sessao_f1(duracao)
            linha['Diferença para o líder'] = tempo_sessao_f1(r.get('gap_to_leader'), diferenca=True)
        if pneus is not None:
            compostos = pneus.loc[pneus['Nº'].eq(numero), 'Pneu'].drop_duplicates().tolist()
            linha['Pneus usados (voltas)'] = (resumo_voltas or {}).get(numero) or (' · '.join(compostos) if compostos else 'Não informado')
        linha['Voltas'] = r.get('number_of_laps')
        linha['Situação'] = next((sigla for sigla in ('dsq', 'dns', 'dnf') if r.get(sigla)), '').upper()
        linhas.append(linha)
    return pd.DataFrame(linhas)


# ══════════════════════════════════════════════════════════════════════════
# Central OpenF1 completa — os 18 endpoints gratuitos (sessões encerradas, 2023+)
# Limite gratuito da fonte: 3 consultas/s e 30/min por IP, compartilhado por todos
# os usuários do app. Tudo abaixo é carregado sob demanda e guardado em cache.
# ══════════════════════════════════════════════════════════════════════════
OPENF1_MAX_POR_MINUTO = 28
OPENF1_INTERVALO_MIN = 0.35
OPENF1_ESPERA_MAXIMA = 12
OPENF1_LIMITE_BYTES = 8 * 1024 * 1024


class LimiteOpenF1(OSError):
    """Limite de consultas gratuito da fonte atingido; tentar de novo em instantes."""




_CONTROLE_OPENF1 = {'lock': RLock(), 'instantes': deque()}   # um por processo, compartilhado por todos os usuários


def _controle_openf1():
    return _CONTROLE_OPENF1


def _aguardar_vaga_openf1(controle=None, relogio=time.monotonic, dormir=time.sleep):
    """Mantém o app dentro de 3 consultas/s e 28/min (a fonte permite 30/min)."""
    controle = _controle_openf1() if controle is None else controle
    with controle['lock']:
        inicio = relogio()
        while True:
            agora = relogio()
            instantes = controle['instantes']
            while instantes and agora - instantes[0] > 60:
                instantes.popleft()
            espera = 0.0
            if len(instantes) >= OPENF1_MAX_POR_MINUTO:
                espera = 60 - (agora - instantes[0]) + 0.05
            if instantes:
                espera = max(espera, OPENF1_INTERVALO_MIN - (agora - instantes[-1]))
            if espera <= 0:
                instantes.append(agora)
                return
            if agora - inicio + espera > OPENF1_ESPERA_MAXIMA:
                raise LimiteOpenF1('Limite de consultas gratuito do OpenF1 atingido. Aguarde cerca de 1 minuto e tente de novo.')
            dormir(espera + 0.001)   # folga mínima: evita laço quando a diferença é só ruído de ponto flutuante


def _url_openf1(endpoint, filtros):
    """filtros: lista de (campo, operador, valor), ex.: ('date', '>=', '2026-11-08T17:00:00+00:00')."""
    partes = [f"{campo}{operador}{quote(str(valor), safe=':-.')}" for campo, operador, valor in filtros]
    return f'{OPENF1_API}/{endpoint}?' + '&'.join(partes)


def _buscar_openf1(endpoint, filtros, limite_bytes=OPENF1_LIMITE_BYTES, timeout=25):
    _aguardar_vaga_openf1()
    req = urllib.request.Request(_url_openf1(endpoint, filtros),
                                 headers={'User-Agent': 'BolaoF1-2026/1.0', 'Accept': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resposta:
            conteudo = resposta.read(limite_bytes + 1)
    except urllib.error.HTTPError as erro:
        if erro.code == 404:      # a fonte responde 404 quando não há registros
            return []
        raise
    if len(conteudo) > limite_bytes:
        raise ValueError('Resposta pública maior que o esperado.')
    registros = json.loads(conteudo.decode('utf-8'))
    if not isinstance(registros, list) or any(not isinstance(r, dict) for r in registros):
        raise ValueError('Resposta inesperada do OpenF1.')
    return registros




# ── utilitários ──
def _dt_f1(serie):
    return pd.to_datetime(serie, utc=True, format='ISO8601', errors='coerce').astype('datetime64[ns, UTC]')


def _num_f1(df, coluna):
    return pd.to_numeric(df[coluna], errors='coerce') if coluna in df else pd.Series(np.nan, index=df.index, dtype='float64')


def _hora_br_f1(instante):
    return instante.tz_convert(fuso_br).strftime('%d/%m %H:%M:%S') if pd.notna(instante) else '—'


def mapa_pilotos_f1(pilotos):
    mapa = {}
    for p in pilotos or []:
        n = _inteiro_f1(p.get('driver_number'))
        if n is None:
            continue
        cor = str(p.get('team_colour') or '').strip().lstrip('#')
        mapa[n] = {'sigla': p.get('name_acronym') or f'#{n}',
                   'nome': p.get('full_name') or p.get('broadcast_name') or f'Piloto #{n}',
                   'equipe': p.get('team_name') or '—', 'cor': f'#{cor}' if len(cor) == 6 else None,
                   'foto': p.get('headshot_url')}
    return mapa


def _info_piloto_f1(mapa, numero):
    n = _inteiro_f1(numero)
    return mapa.get(n) or {'sigla': f'#{n}', 'nome': f'Piloto #{n}', 'equipe': '—', 'cor': None, 'foto': None}


def cores_graficos_f1(numeros, mapa):
    """Cor de equipe por piloto; companheiros de equipe recebem tons diferentes."""
    paleta = ['#e10600', '#1e90ff', '#2ecc71', '#f1c40f', '#9b59b6', '#e67e22']
    usadas, saida = set(), []
    for i, n in enumerate(numeros):
        cor = _info_piloto_f1(mapa, n)['cor'] or paleta[i % len(paleta)]
        if cor in usadas:
            r, g, b = (int(cor[k:k + 2], 16) for k in (1, 3, 5))
            cor = '#%02x%02x%02x' % tuple(int(c + (255 - c) * 0.55) for c in (r, g, b))
        usadas.add(cor)
        saida.append(cor)
    return saida


# ── voltas, setores e velocidades (laps) ──
def resumo_voltas_f1(voltas, mapa):
    """Melhor volta, melhores setores, volta ideal e velocidades por piloto. 🟣 = melhor da sessão."""
    df = pd.DataFrame(sem_voltas_finais_sem_tempo_f1(voltas))
    if df.empty or 'driver_number' not in df:
        return pd.DataFrame(), {}
    for c in ('lap_duration', 'duration_sector_1', 'duration_sector_2', 'duration_sector_3', 'i1_speed', 'i2_speed', 'st_speed'):
        df[c] = _num_f1(df, c)
    df['lap_number'] = _num_f1(df, 'lap_number')
    df['driver_number'] = pd.to_numeric(df['driver_number'], errors='coerce')
    df = df.dropna(subset=['driver_number'])
    linhas = []
    for numero, g in df.groupby('driver_number'):
        validas = g[g['lap_duration'].notna()]
        melhor = validas.loc[validas['lap_duration'].idxmin()] if len(validas) else None
        setores = [g[f'duration_sector_{k}'].min() for k in (1, 2, 3)]
        info = _info_piloto_f1(mapa, numero)
        linhas.append({'numero': int(numero), 'sigla': info['sigla'], 'equipe': info['equipe'],
                       'tempo': melhor['lap_duration'] if melhor is not None else np.nan,
                       'volta': int(melhor['lap_number']) if melhor is not None and pd.notna(melhor['lap_number']) else None,
                       's1': setores[0], 's2': setores[1], 's3': setores[2],
                       'ideal': sum(setores) if not any(pd.isna(s) for s in setores) else np.nan,
                       'vmax': g['st_speed'].max(), 'i1': g['i1_speed'].max(), 'i2': g['i2_speed'].max(),
                       # última volta completada (e não a quantidade de registros: a fonte às vezes omite uma volta)
                       'voltas': int(g['lap_number'].max()) if g['lap_number'].notna().any() else len(g)})
    t = pd.DataFrame(linhas).sort_values('tempo', na_position='last').reset_index(drop=True)
    recordes = {}
    for chave, usar_max in (('tempo', False), ('s1', False), ('s2', False), ('s3', False), ('vmax', True)):
        validos = t.dropna(subset=[chave])
        if len(validos):
            linha = validos.loc[validos[chave].idxmax() if usar_max else validos[chave].idxmin()]
            recordes[chave] = {'valor': float(linha[chave]), 'sigla': linha['sigla']}

    def roxo(chave, linha, texto):
        melhor = recordes.get(chave)
        return texto + (' 🟣' if melhor and pd.notna(linha[chave]) and abs(linha[chave] - melhor['valor']) < 1e-9 else '')

    saida = pd.DataFrame({
        'Piloto': t['sigla'], 'Equipe': t['equipe'],
        'Melhor volta': [roxo('tempo', l, tempo_sessao_f1(None if pd.isna(l['tempo']) else l['tempo'])) for _, l in t.iterrows()],
        'Volta nº': [l['volta'] if l['volta'] is not None else '—' for _, l in t.iterrows()],
        'S1': [roxo('s1', l, '—' if pd.isna(l['s1']) else f"{l['s1']:.3f}") for _, l in t.iterrows()],
        'S2': [roxo('s2', l, '—' if pd.isna(l['s2']) else f"{l['s2']:.3f}") for _, l in t.iterrows()],
        'S3': [roxo('s3', l, '—' if pd.isna(l['s3']) else f"{l['s3']:.3f}") for _, l in t.iterrows()],
        'Volta ideal': [tempo_sessao_f1(None if pd.isna(v) else v) for v in t['ideal']],
        'Vel. máx. (km/h)': [roxo('vmax', l, '—' if pd.isna(l['vmax']) else f"{l['vmax']:.0f}") for _, l in t.iterrows()],
        'Voltas': t['voltas'],
    })
    return saida, recordes


def evolucao_voltas_f1(voltas, mapa, numeros, limite=LIMITE_VOLTA_LENTA_F1):
    """Tempo de volta por volta (colunas = siglas). Voltas acima de 107% da melhor do piloto saem do gráfico."""
    df = pd.DataFrame(voltas or [])
    if df.empty or 'driver_number' not in df:
        return pd.DataFrame()
    df['driver_number'] = pd.to_numeric(df['driver_number'], errors='coerce')
    df['lap_number'] = _num_f1(df, 'lap_number')
    df['lap_duration'] = _num_f1(df, 'lap_duration')
    colunas = {}
    for n in numeros:
        g = df[(df['driver_number'] == n) & df['lap_duration'].notna()].set_index('lap_number')['lap_duration']
        if g.empty:
            continue
        colunas[_info_piloto_f1(mapa, n)['sigla']] = g[g <= g.min() * limite]
    if not colunas:
        return pd.DataFrame()
    todas = sorted(int(v) for v in df['lap_number'].dropna().unique())
    saida = pd.DataFrame(colunas)
    saida.index = saida.index.astype(int)
    return saida.reindex(todas)


def tabela_voltas_piloto_f1(voltas, numero):
    df = pd.DataFrame(sem_voltas_finais_sem_tempo_f1(voltas))
    if df.empty or 'driver_number' not in df:
        return pd.DataFrame()
    df = df[pd.to_numeric(df['driver_number'], errors='coerce') == numero].copy()
    df['lap_number'] = _num_f1(df, 'lap_number')
    df = df.sort_values('lap_number')

    def f3(v):
        return '—' if pd.isna(v) else f'{v:.3f}'
    return pd.DataFrame({
        'Volta': df['lap_number'].astype('Int64'),
        'Tempo': [tempo_sessao_f1(None if pd.isna(v) else v) for v in _num_f1(df, 'lap_duration')],
        'S1': [f3(v) for v in _num_f1(df, 'duration_sector_1')], 'S2': [f3(v) for v in _num_f1(df, 'duration_sector_2')],
        'S3': [f3(v) for v in _num_f1(df, 'duration_sector_3')],
        'Vel. I1': _num_f1(df, 'i1_speed').round(0).astype('Int64'), 'Vel. I2': _num_f1(df, 'i2_speed').round(0).astype('Int64'),
        'Vel. reta': _num_f1(df, 'st_speed').round(0).astype('Int64'),
        'Saída do box': ['sim' if bool(v) else '' for v in df['is_pit_out_lap']] if 'is_pit_out_lap' in df else '',
    }).reset_index(drop=True)


# ── tempo de cada volta, posições e intervalos ──
def _voltas_df_f1(voltas):
    colunas = ['driver_number', 'lap_number', 'inicio', 'fim', 'lap_duration']
    df = pd.DataFrame(voltas or [])
    if df.empty or not {'driver_number', 'lap_number'}.issubset(df.columns):
        return pd.DataFrame(columns=colunas)
    df['driver_number'] = pd.to_numeric(df['driver_number'], errors='coerce')
    df['lap_number'] = pd.to_numeric(df['lap_number'], errors='coerce')
    df['lap_duration'] = _num_f1(df, 'lap_duration')
    df['inicio'] = _dt_f1(df['date_start']) if 'date_start' in df else pd.Series(pd.NaT, index=df.index, dtype='datetime64[ns, UTC]')
    df = df.dropna(subset=['driver_number', 'lap_number']).sort_values(['driver_number', 'lap_number']).copy()
    proxima = df.groupby('driver_number')['inicio'].shift(-1)
    df['fim'] = proxima.fillna(df['inicio'] + pd.to_timedelta(df['lap_duration'], unit='s'))
    df['driver_number'] = df['driver_number'].astype('int64')
    df['lap_number'] = df['lap_number'].astype('int64')
    return df[colunas]


def _por_volta_f1(registros, voltas, campo, coluna_tempo='fim'):
    """Último valor de `campo` registrado até o fim de cada volta (merge por tempo)."""
    v = _voltas_df_f1(voltas).dropna(subset=[coluna_tempo])
    r = pd.DataFrame(registros or [])
    if v.empty or r.empty or not {'date', 'driver_number', campo}.issubset(r.columns):
        return pd.DataFrame()
    r = r.assign(data=_dt_f1(r['date']), driver_number=pd.to_numeric(r['driver_number'], errors='coerce'),
                 valor=pd.to_numeric(r[campo], errors='coerce')).dropna(subset=['data', 'driver_number', 'valor'])
    r['driver_number'] = r['driver_number'].astype('int64')
    r = r.sort_values('data')
    m = pd.merge_asof(v[['driver_number', 'lap_number', coluna_tempo]].sort_values(coluna_tempo), r[['data', 'driver_number', 'valor']],
                      left_on=coluna_tempo, right_on='data', by='driver_number', direction='backward')
    larga = m.pivot_table(index='lap_number', columns='driver_number', values='valor', aggfunc='last')
    return larga.sort_index()


def posicoes_por_volta_f1(posicoes, voltas):
    return _por_volta_f1(posicoes, voltas, 'position')


def diferenca_lider_por_volta_f1(intervalos, voltas):
    return _por_volta_f1(intervalos, voltas, 'gap_to_leader')


def _trocar_colunas_por_sigla_f1(larga, mapa):
    if larga.empty:
        return larga
    saida = larga.copy()
    saida.columns = [_info_piloto_f1(mapa, c)['sigla'] for c in saida.columns]
    return saida






# ── ultrapassagens (overtakes) ──
def tabela_ultrapassagens_f1(ultrapassagens, voltas, mapa):
    """Cada ultrapassagem com a volta aproximada; mais um ranking de quem ultrapassou e foi ultrapassado."""
    u = pd.DataFrame(ultrapassagens or [])
    if u.empty or not {'date', 'overtaking_driver_number', 'overtaken_driver_number'}.issubset(u.columns):
        return pd.DataFrame(), pd.DataFrame()
    u = u.assign(data=_dt_f1(u['date']), por=pd.to_numeric(u['overtaking_driver_number'], errors='coerce'),
                 sofreu=pd.to_numeric(u['overtaken_driver_number'], errors='coerce'),
                 pos=_num_f1(u, 'position')).dropna(subset=['data', 'por', 'sofreu']).sort_values('data')
    u['por'] = u['por'].astype('int64')
    v = _voltas_df_f1(voltas).dropna(subset=['inicio'])
    u['volta'] = np.nan
    if not v.empty:
        m = pd.merge_asof(u[['data', 'por']].reset_index().sort_values('data'), v[['driver_number', 'lap_number', 'inicio']].sort_values('inicio'),
                          left_on='data', right_on='inicio', left_by='por', right_by='driver_number', direction='backward')
        u.loc[m['index'].values, 'volta'] = m['lap_number'].values
    lista = pd.DataFrame({
        'Volta': u['volta'].astype('Int64'), 'Hora (Brasília)': [_hora_br_f1(d) for d in u['data']],
        'Ultrapassou': [_info_piloto_f1(mapa, n)['sigla'] for n in u['por']],
        'Ultrapassado': [_info_piloto_f1(mapa, n)['sigla'] for n in u['sofreu']],
        'Nova posição': u['pos'].astype('Int64')}).reset_index(drop=True)
    feitas = u.groupby('por').size()
    sofridas = u.groupby('sofreu').size()
    numeros = sorted(set(feitas.index) | set(int(x) for x in sofridas.index))
    ranking = pd.DataFrame({'Piloto': [_info_piloto_f1(mapa, n)['sigla'] for n in numeros],
                            'Ultrapassagens feitas': [int(feitas.get(n, 0)) for n in numeros],
                            'Ultrapassagens sofridas': [int(sofridas.get(n, 0)) for n in numeros]})
    return lista, ranking.sort_values(['Ultrapassagens feitas', 'Ultrapassagens sofridas'], ascending=[False, True]).reset_index(drop=True)


# ── pit stops (pit) e estratégia (stints) ──
def tabela_pit_stops_f1(pits, mapa):
    df = pd.DataFrame(pits or [])
    if df.empty or 'driver_number' not in df:
        return pd.DataFrame()
    pista = _num_f1(df, 'lane_duration')
    if 'pit_duration' in df:          # nome antigo do mesmo dado em sessões mais antigas
        pista = pista.fillna(_num_f1(df, 'pit_duration'))
    df = df.assign(pista=pista, parado=_num_f1(df, 'stop_duration'), volta=_num_f1(df, 'lap_number'),
                   data=_dt_f1(df['date']) if 'date' in df else pd.NaT)
    df['numero'] = pd.to_numeric(df['driver_number'], errors='coerce')
    df = df.dropna(subset=['numero']).sort_values(['volta', 'data'])
    return pd.DataFrame({
        'Volta': df['volta'].astype('Int64').values,
        'Piloto': [_info_piloto_f1(mapa, n)['sigla'] for n in df['numero']],
        'Equipe': [_info_piloto_f1(mapa, n)['equipe'] for n in df['numero']],
        'Hora (Brasília)': [_hora_br_f1(d) for d in df['data']],
        'Parado (s)': df['parado'].values, 'Tempo no box (s)': df['pista'].values}).reset_index(drop=True)


def ranking_pit_stops_f1(tabela):
    """Paradas mais rápidas (tempo parado; se a fonte não tiver, tempo no box) e média por equipe."""
    if tabela.empty:
        return pd.DataFrame(), pd.DataFrame()
    coluna = 'Parado (s)' if tabela['Parado (s)'].notna().any() else 'Tempo no box (s)'
    validas = tabela.dropna(subset=[coluna])
    melhores = validas.sort_values(coluna).head(10)[['Piloto', 'Equipe', 'Volta', coluna]].reset_index(drop=True)
    equipes = (validas.groupby('Equipe')[coluna].agg(['count', 'mean', 'min']).reset_index()
               .rename(columns={'count': 'Paradas', 'mean': 'Média (s)', 'min': 'Melhor (s)'}).sort_values('Média (s)').reset_index(drop=True))
    return melhores, equipes


def estrategia_texto_f1(voltas_pneu, mapa):
    """Um quadrado por volta, na cor do pneu; | marca a troca. Usa o resultado de voltas_por_pneu_f1."""
    if voltas_pneu.empty:
        return pd.DataFrame()
    linhas = []
    for numero, g in voltas_pneu.sort_values(['driver_number', 'Volta']).groupby('driver_number'):
        partes, anterior = [], None
        for _, v in g.iterrows():
            if anterior is not None and v['Trecho'] != anterior:
                partes.append('│')
            partes.append(str(v['Pneu']).split()[0])
            anterior = v['Trecho']
        linhas.append({'Piloto': _info_piloto_f1(mapa, numero)['sigla'], 'Paradas': int(g['Trecho'].nunique() - 1),
                       'Estratégia (1 quadrado = 1 volta)': ''.join(partes)})
    return pd.DataFrame(linhas)


# ── controle de prova (race_control) ──
EMOJI_BANDEIRA_F1 = {'GREEN': '🟢', 'YELLOW': '🟡', 'DOUBLE YELLOW': '🟡🟡', 'RED': '🔴', 'BLUE': '🔵', 'CHEQUERED': '🏁',
                     'BLACK AND WHITE': '⚫⚪', 'BLACK': '⚫', 'CLEAR': '✅', 'ORANGE': '🟠'}


def tabela_controle_prova_f1(mensagens, mapa):
    df = pd.DataFrame(mensagens or [])
    if df.empty:
        return pd.DataFrame(), {}
    df['data'] = _dt_f1(df['date']) if 'date' in df else pd.NaT
    df = df.sort_values('data')
    texto = df['message'].fillna('').astype(str) if 'message' in df else pd.Series('', index=df.index)
    categoria = df['category'].fillna('').astype(str) if 'category' in df else pd.Series('', index=df.index)
    bandeira = df['flag'].fillna('').astype(str) if 'flag' in df else pd.Series('', index=df.index)
    maiusc = texto.str.upper()
    resumo = {'Bandeiras amarelas': int(bandeira.str.contains('YELLOW').sum()),
              'Bandeiras vermelhas': int((bandeira == 'RED').sum()),
              'Safety car': int((maiusc.str.contains('SAFETY CAR DEPLOYED') & ~maiusc.str.contains('VIRTUAL')).sum()),
              'Safety car virtual': int(maiusc.str.contains('VIRTUAL SAFETY CAR DEPLOYED').sum()),
              'Penalidades': int(maiusc.str.contains('PENALTY').sum()),
              'Investigações / anotações': int((maiusc.str.contains('UNDER INVESTIGATION') | maiusc.str.contains('NOTED')).sum())}
    pilotos = _num_f1(df, 'driver_number')
    tabela = pd.DataFrame({
        'Hora (Brasília)': [_hora_br_f1(d) for d in df['data']],
        'Volta': _num_f1(df, 'lap_number').astype('Int64').values,
        'Categoria': categoria.values,
        'Bandeira': [(EMOJI_BANDEIRA_F1.get(b, '') + ' ' + b).strip() for b in bandeira],
        'Piloto': [_info_piloto_f1(mapa, n)['sigla'] if pd.notna(n) else '' for n in pilotos],
        'Mensagem': texto.values}).reset_index(drop=True)
    return tabela, resumo


# ── clima (weather) ──
def resumo_clima_f1(clima):
    df = pd.DataFrame(clima or [])
    if df.empty or 'date' not in df:
        return {}, pd.DataFrame()
    df['data'] = _dt_f1(df['date'])
    df = df.dropna(subset=['data']).sort_values('data')
    campos = {'air_temperature': 'Ar (°C)', 'track_temperature': 'Pista (°C)', 'humidity': 'Umidade (%)',
              'wind_speed': 'Vento (m/s)', 'pressure': 'Pressão (mbar)'}
    series = pd.DataFrame({rotulo: _num_f1(df, campo).values for campo, rotulo in campos.items()},
                          index=df['data'].dt.tz_convert(fuso_br).dt.tz_localize(None))
    chuva = _num_f1(df, 'rainfall')
    resumo = {'ar_media': series['Ar (°C)'].mean(), 'pista_media': series['Pista (°C)'].mean(),
              'pista_max': series['Pista (°C)'].max(), 'umidade_media': series['Umidade (%)'].mean(),
              'vento_max': series['Vento (m/s)'].max(), 'minutos_chuva': int((chuva > 0).sum()),
              'registros': len(df)}
    return resumo, series.dropna(axis=1, how='all')


# ── rádio das equipes (team_radio) ──
def tabela_radio_f1(radios, mapa):
    itens = []
    for r in radios or []:
        url = r.get('recording_url')
        if not (isinstance(url, str) and url.startswith('https://')):
            continue
        info = _info_piloto_f1(mapa, r.get('driver_number'))
        itens.append({'data': _dt_f1(pd.Series([r.get('date')]))[0], 'sigla': info['sigla'], 'nome': info['nome'], 'url': url,
                      'numero': _inteiro_f1(r.get('driver_number'))})
    itens.sort(key=lambda i: (pd.isna(i['data']), i['data']))
    for i in itens:
        i['hora'] = _hora_br_f1(i['data'])
    return itens


# ── grid de largada (starting_grid) ──
def tabela_grid_f1(grid, resultados, mapa):
    g = pd.DataFrame(grid or [])
    if g.empty or not {'driver_number', 'position'}.issubset(g.columns):
        return pd.DataFrame()
    final = {_inteiro_f1(r.get('driver_number')): r for r in resultados or []}
    linhas = []
    for _, l in g.assign(position=_num_f1(g, 'position')).sort_values('position').iterrows():
        n = _inteiro_f1(l['driver_number'])
        info = _info_piloto_f1(mapa, n)
        chegada = final.get(n, {})
        pos_final = chegada.get('position')
        saldo = ''
        if pd.notna(l['position']) and isinstance(pos_final, (int, float)):
            d = int(l['position'] - pos_final)
            saldo = f'▲ {d}' if d > 0 else (f'▼ {-d}' if d < 0 else '=')
        status = 'DNF' if chegada.get('dnf') else ('DNS' if chegada.get('dns') else ('DSQ' if chegada.get('dsq') else ''))
        linhas.append({'Largada': int(l['position']) if pd.notna(l['position']) else None, 'Piloto': info['nome'], 'Equipe': info['equipe'],
                       'Volta da classificação': tempo_sessao_f1(l.get('lap_duration') if pd.notna(l.get('lap_duration')) else None),
                       'Chegada': pos_final if pos_final is not None else '—', 'Posições ganhas/perdidas': saldo, 'Situação': status})
    return pd.DataFrame(linhas)


# ── campeonato (championship_drivers / championship_teams) ──
def tabela_campeonato_pilotos_f1(registros, mapa):
    df = pd.DataFrame(registros or [])
    if df.empty or 'driver_number' not in df:
        return pd.DataFrame()
    for c in ('position_current', 'position_start', 'points_current', 'points_start'):
        df[c] = _num_f1(df, c)
    df = df.sort_values('position_current')
    return pd.DataFrame({
        'Pos.': df['position_current'].astype('Int64').values,
        'Piloto': [_info_piloto_f1(mapa, n)['nome'] for n in df['driver_number']],
        'Equipe': [_info_piloto_f1(mapa, n)['equipe'] for n in df['driver_number']],
        'Pontos': df['points_current'].values, 'Pontos na etapa': (df['points_current'] - df['points_start']).values,
        'Pos. antes': df['position_start'].astype('Int64').values,
        'Variação': [('▲ %d' % (a - b) if a > b else ('▼ %d' % (b - a) if a < b else '=')) if pd.notna(a) and pd.notna(b) else ''
                     for a, b in zip(df['position_start'], df['position_current'])]}).reset_index(drop=True)


def tabela_campeonato_equipes_f1(registros):
    df = pd.DataFrame(registros or [])
    if df.empty or 'team_name' not in df:
        return pd.DataFrame()
    for c in ('position_current', 'position_start', 'points_current', 'points_start'):
        df[c] = _num_f1(df, c)
    df = df.sort_values('position_current')
    return pd.DataFrame({'Pos.': df['position_current'].astype('Int64').values, 'Equipe': df['team_name'].values,
                         'Pontos': df['points_current'].values, 'Pontos na etapa': (df['points_current'] - df['points_start']).values,
                         'Pos. antes': df['position_start'].astype('Int64').values}).reset_index(drop=True)


# ── informações do GP (meetings) e calendário ──
def dados_gp_f1(gp):
    def v(chave):
        return gp.get(chave) or None
    return {'oficial': v('meeting_official_name') or v('meeting_name'), 'circuito': v('circuit_short_name'), 'local': v('location'),
            'pais': v('country_name'), 'tipo': v('circuit_type'), 'bandeira': v('country_flag'), 'imagem': v('circuit_image'),
            'info': v('circuit_info_url'), 'fuso': v('gmt_offset')}


def tabela_calendario_f1(reunioes, agora):
    linhas = []
    for gp in sorted((g for g in reunioes if 'Grand Prix' in g.get('meeting_name', '')), key=data_sessao_f1):
        inicio = data_sessao_f1(gp)
        fim = datetime.fromisoformat(gp['date_end'].replace('Z', '+00:00')).astimezone(fuso_br) if gp.get('date_end') else None
        situacao = 'Cancelado' if gp.get('is_cancelled') else ('Encerrado' if fim and fim < agora else ('Em andamento' if inicio <= agora else 'Próximo'))
        linhas.append({'Data': f'{inicio:%d/%m}' + (f' – {fim:%d/%m}' if fim else ''), 'Grande Prêmio': gp['meeting_name'].removesuffix(' Grand Prix'),
                       'Circuito': gp.get('circuit_short_name') or '—', 'Local': gp.get('location') or '—', 'País': gp.get('country_name') or '—',
                       'Tipo': gp.get('circuit_type') or '—', 'Situação': situacao})
    return pd.DataFrame(linhas)


# ── telemetria (car_data) e trajetória (location) ──
def janela_volta_f1(voltas, numero, volta):
    df = _voltas_df_f1(voltas)
    l = df[(df['driver_number'] == int(numero)) & (df['lap_number'] == int(volta))]
    if l.empty or pd.isna(l.iloc[0]['inicio']):
        return None
    inicio, fim = l.iloc[0]['inicio'], l.iloc[0]['fim']
    if pd.isna(fim):
        return None
    formato = '%Y-%m-%dT%H:%M:%S.%f+00:00'
    return inicio.strftime(formato), fim.strftime(formato)


def preparar_telemetria_f1(car, loc, inicio_iso):
    t0 = pd.to_datetime(inicio_iso, utc=True, format='ISO8601')
    c = pd.DataFrame(car or [])
    if not c.empty and 'date' in c:
        c['t'] = (_dt_f1(c['date']) - t0).dt.total_seconds()
        for k in ('speed', 'throttle', 'brake', 'n_gear', 'rpm', 'drs'):
            c[k] = _num_f1(c, k)
        c = c.sort_values('t')[['t', 'speed', 'throttle', 'brake', 'n_gear', 'rpm', 'drs']].reset_index(drop=True)
        dt = c['t'].diff().fillna(0).clip(lower=0)
        c['distancia'] = (c['speed'].fillna(0) / 3.6 * dt).cumsum()
    else:
        c = pd.DataFrame(columns=['t', 'speed', 'throttle', 'brake', 'n_gear', 'rpm', 'drs', 'distancia'])
    l = pd.DataFrame(loc or [])
    if not l.empty and 'date' in l:
        l['t'] = (_dt_f1(l['date']) - t0).dt.total_seconds()
        for k in ('x', 'y', 'z'):
            l[k] = _num_f1(l, k)
        l = l.sort_values('t')[['t', 'x', 'y', 'z']].reset_index(drop=True)
    else:
        l = pd.DataFrame(columns=['t', 'x', 'y', 'z'])
    return {'car': c, 'loc': l}


def alinhar_por_distancia_f1(telemetrias, passo=10):
    """telemetrias: {rótulo: DataFrame}. Reamostra cada volta a cada `passo` metros para comparar pilotos.
    Retorna ({canal: DataFrame}, delta_s) com delta = tempo do 2º menos o do 1º (positivo = 1º à frente)."""
    validas = {k: v for k, v in telemetrias.items() if len(v) > 3 and v['distancia'].iloc[-1] > 0}
    if not validas:
        return {}, pd.DataFrame()
    fim = min(v['distancia'].iloc[-1] for v in validas.values())
    grade = np.arange(0, fim, passo)
    canais = {c: pd.DataFrame({k: np.interp(grade, v['distancia'], v[c].fillna(0)) for k, v in validas.items()}, index=grade)
              for c in ('speed', 'throttle', 'brake', 'n_gear', 'rpm')}
    tempos = pd.DataFrame({k: np.interp(grade, v['distancia'], v['t']) for k, v in validas.items()}, index=grade)
    delta = pd.DataFrame()
    if len(validas) >= 2:
        a, b = list(validas)[:2]
        delta = pd.DataFrame({f'{b} − {a} (s)': tempos[b] - tempos[a]}, index=grade)
    return canais, delta


def dominios_mapa_f1(trajetorias):
    """Mesmo tamanho nos dois eixos para o traçado não ficar deformado."""
    xs = pd.concat([t['x'] for t in trajetorias if len(t)]).dropna() if trajetorias else pd.Series(dtype=float)
    ys = pd.concat([t['y'] for t in trajetorias if len(t)]).dropna() if trajetorias else pd.Series(dtype=float)
    if xs.empty or ys.empty:
        return None
    lado = max(xs.max() - xs.min(), ys.max() - ys.min()) * 1.05 or 1
    cx, cy = (xs.max() + xs.min()) / 2, (ys.max() + ys.min()) / 2
    return [cx - lado / 2, cx + lado / 2], [cy - lado / 2, cy + lado / 2]
