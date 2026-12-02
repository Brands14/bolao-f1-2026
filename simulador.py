"""Simulador da corrida: perfil de cada palpiteiro e cenários de resultado.

Módulo sem Streamlit e sem app.py: recebe os palpites, os gabaritos e a função de pontuação do
regulamento (calcular_pontos_sessao), para usar exatamente a mesma conta do bolão.

Regra de justiça: o perfil e o "palpite típico" usam SOMENTE sessões com gabarito homologado.
Um palpite de sessão ainda aberta nunca entra aqui, nem do próprio participante, para que o
simulador não vire uma forma de espiar o palpite dos rivais antes do fechamento.
"""
from collections import Counter

import pandas as pd

POSICOES = [f'P{i}' for i in range(1, 11)]
ESPECIAIS = ['VoltaRapida', 'PrimeiroAbandono', 'MaisUltrapassagens']
SEM_PILOTO = {'', 'nan', 'None'}


def _valor(registro, campo):
    v = registro.get(campo, '')
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ''
    v = str(v).strip()
    return '' if v in SEM_PILOTO else v


def historico_apurado(palpites, gabaritos, nome, tipo, ordem_gps, ultimos=None):
    """[(gp, palpite, gabarito)] das sessões homologadas do tipo, em ordem de calendário (mais antigas primeiro)."""
    if palpites is None or palpites.empty or gabaritos is None or gabaritos.empty:
        return []
    meus = palpites.loc[(palpites['Usuario'] == nome) & (palpites['Tipo'] == tipo)].drop_duplicates(['GP'], keep='last')
    oficiais = gabaritos.loc[gabaritos['Tipo'] == tipo].drop_duplicates(['GP'], keep='last').set_index('GP')
    posicao = {gp: i for i, gp in enumerate(ordem_gps)}
    pares = [(r['GP'], r, oficiais.loc[r['GP']].to_dict()) for r in meus.to_dict('records') if r['GP'] in oficiais.index]
    pares.sort(key=lambda p: posicao.get(p[0], len(ordem_gps)))
    return pares[-ultimos:] if ultimos else pares


def palpite_tipico(historico, campos):
    """O palpite "de costume": em cada posição, o piloto mais escolhido, sem repetir piloto entre posições.

    Empate na contagem fica com o mais recente. Especiais são independentes das posições."""
    tipico, usados = {}, set()
    for campo in campos:
        escolhas = [_valor(p, campo) for _, p, _ in historico]
        escolhas = [e for e in escolhas if e]
        if not escolhas:
            tipico[campo] = ''
            continue
        contagem = Counter(escolhas)
        recencia = {piloto: i for i, piloto in enumerate(escolhas)}   # maior índice = mais recente
        candidatos = sorted(contagem, key=lambda p: (contagem[p], recencia[p]), reverse=True)
        if campo in POSICOES:
            candidatos = [c for c in candidatos if c not in usados] or ['']
        tipico[campo] = candidatos[0]
        if campo in POSICOES and candidatos[0]:
            usados.add(candidatos[0])
    return tipico


def perfil_corrida(historico):
    """Tendências na corrida principal: favoritos, acertos e o costume de inverter posições."""
    total = len(historico)
    vencedores = Counter(_valor(p, 'P1') for _, p, _ in historico if _valor(p, 'P1'))
    acerto_p1 = sum(1 for _, p, g in historico if _valor(p, 'P1') and _valor(p, 'P1') == _valor(g, 'P1'))
    inverteu = sum(1 for _, p, g in historico
                   if _valor(p, 'P1') and _valor(p, 'P1') == _valor(g, 'P2') and _valor(p, 'P2') == _valor(g, 'P1'))
    podio_fora_de_ordem = 0
    podio_exato = 0
    vencedor_em_2 = 0
    for _, p, g in historico:
        meu = [_valor(p, c) for c in ('P1', 'P2', 'P3')]
        real = [_valor(g, c) for c in ('P1', 'P2', 'P3')]
        if all(meu) and all(real):
            if meu == real:
                podio_exato += 1
            elif set(meu) == set(real):
                podio_fora_de_ordem += 1
        if _valor(p, 'P2') and _valor(p, 'P2') == _valor(g, 'P1'):
            vencedor_em_2 += 1
    no_top10_fora_da_posicao = []
    for _, p, g in historico:
        real = {_valor(g, c): c for c in POSICOES if _valor(g, c)}
        quase = sum(1 for c in POSICOES if _valor(p, c) in real and real[_valor(p, c)] != c)
        no_top10_fora_da_posicao.append(quase)
    return {
        'corridas': total,
        'favoritos_vitoria': vencedores.most_common(3),
        'acerto_vencedor': acerto_p1,
        'inverteu_1_e_2': inverteu,
        'vencedor_real_em_2': vencedor_em_2,
        'podio_exato': podio_exato,
        'podio_fora_de_ordem': podio_fora_de_ordem,
        'quase_acertos_por_corrida': (sum(no_top10_fora_da_posicao) / total) if total else 0.0,
    }


def perfil_pole(historico):
    favoritos = Counter(_valor(p, 'Pole') for _, p, _ in historico if _valor(p, 'Pole'))
    acertos = sum(1 for _, p, g in historico if _valor(p, 'Pole') and _valor(p, 'Pole') == _valor(g, 'Pole'))
    return {'sessoes': len(historico), 'favoritos': favoritos.most_common(3), 'acertos': acertos}


def pontos_no_cenario(palpite, resultado, tipo, calcular):
    """Pontos de um palpite contra um resultado imaginado, pela mesma regra do bolão."""
    if not any(_valor(resultado, c) for c in resultado):
        return 0
    return int(calcular({**palpite, 'Tipo': tipo}, resultado))


def acertos_minimos(pontos, valores):
    """Menor conjunto de acertos (rótulo, pontos) que soma pelo menos `pontos`.

    valores: [(rótulo, pontos)] dos itens ainda em jogo. Pegar os maiores primeiro dá o menor número
    de acertos. Devolve [] se zero bastar e None se nem acertando tudo der (bônus de sequência à parte)."""
    if pontos <= 0:
        return []
    escolhidos, soma = [], 0
    for rotulo, valor in sorted(valores, key=lambda v: v[1], reverse=True):
        escolhidos.append((rotulo, valor))
        soma += valor
        if soma >= pontos:
            return escolhidos
    return None
