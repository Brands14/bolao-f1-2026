"""Gabarito oficial a partir do OpenF1: regras de conversão e busca dos dados de uma sessão.

Este módulo não depende do Streamlit nem do app.py. Ele só lê o OpenF1 (por f1_dados, que
respeita o limite gratuito de consultas) e devolve os valores do gabarito no formato do bolão,
com a lista do que precisa ser conferido ou preenchido à mão.

Regras (conferidas contra os gabaritos lançados manualmente em 2026):
- Pole: 1º colocado da classificação (ou da classificação sprint), ou seja, quem fez o melhor tempo e
  entra para a estatística, mesmo que largue mais atrás por punição. O grid de largada não é usado.
  Caso real: Las Vegas 2026, Antonelli fez a pole e largou em 6º; a pole do bolão é dele.
- P1 a P10 / P1 a P8: classificação final da corrida (ou da sprint).
- Melhor volta: menor tempo de volta da corrida.
- 1º abandono: quem completou menos voltas entre os que não largaram (DNS) ou abandonaram (DNF).
  Desclassificação não conta. Empate na mesma volta fica em branco, para decisão manual.
- Mais ultrapassagens: quem mais ganhou posições entre a largada (grid oficial) e a chegada, só entre
  os classificados. Não importa se ganhou na pista, nos boxes ou com abandonos à frente. Empate fica
  em branco, para decisão manual.
Qualquer piloto que não exista na lista do bolão deixa o campo em branco e vira pendência.
"""
import unicodedata
from datetime import datetime, timedelta

import f1_dados

# Cidade do evento no OpenF1 para cada GP do bolão (campo "location"). Atualizar a cada temporada.
LOCAL_OPENF1 = {
    'Austrália': 'Melbourne', 'China': 'Shanghai', 'Japão': 'Suzuka', 'Miami': 'Miami Gardens',
    'Canadá': 'Montréal', 'Mônaco': 'Monte Carlo', 'Espanha': 'Barcelona', 'Áustria': 'Spielberg',
    'Reino Unido': 'Silverstone', 'Bélgica': 'Spa-Francorchamps', 'Hungria': 'Budapest',
    'Holanda': 'Zandvoort', 'Itália': 'Monza', 'Madrid': 'Madrid', 'Azerbaijão': 'Baku',
    'Bahrein (Malásia / Sepang)': 'Kuala Lumpur', 'Singapura': 'Marina Bay', 'EUA (Austin)': 'Austin',
    'México': 'Mexico City', 'Brasil': 'São Paulo', 'Las Vegas': 'Las Vegas', 'Catar': 'Lusail',
    'Abu Dhabi': 'Yas Marina',
}
SESSAO_OPENF1 = {'Classificação Principal (Pole)': 'Qualifying', 'Corrida Principal': 'Race',
                 'Qualy Sprint (Pole)': 'Sprint Qualifying', 'Corrida Sprint': 'Sprint'}
ESPERA_APOS_SESSAO = timedelta(hours=2)   # tempo para a fonte publicar o resultado e eventuais punições
SEM_ABANDONO = 'Nenhum / Outro'
# O OpenF1 guarda o grid de largada na sessão de classificação, não na corrida.
CLASSIFICACAO_DO_GRID = {'Corrida Principal': 'Classificação Principal (Pole)', 'Corrida Sprint': 'Qualy Sprint (Pole)'}


class ResultadoIndisponivel(Exception):
    """A fonte ainda não tem (ou não tem completo) o resultado desta sessão."""


def _normalizar(texto):
    return ''.join(c for c in unicodedata.normalize('NFKD', str(texto or '')).casefold()
                   if c.isalnum() and not unicodedata.combining(c))


def mapa_nomes_bolao(pilotos_bolao):
    """{nº do carro: nome no bolão} a partir do sobrenome; quem não casar fica de fora."""
    por_sobrenome = {}
    for nome in pilotos_bolao:
        if nome and nome != SEM_ABANDONO:
            por_sobrenome.setdefault(_normalizar(nome.split()[-1]), []).append(nome)

    def converter(registro):
        sobrenome = registro.get('last_name') or (str(registro.get('full_name') or '').split() or [''])[-1]
        candidatos = por_sobrenome.get(_normalizar(sobrenome), [])
        return candidatos[0] if len(candidatos) == 1 else None
    return converter


def _rotulo(numero, pilotos_openf1):
    registro = pilotos_openf1.get(numero, {})
    return registro.get('name_acronym') or f'#{numero}'


def mais_posicoes_ganhas(resultados, grid):
    """[(ganho, nº do carro)] em ordem decrescente: posição de largada menos posição de chegada.

    Só entram os classificados (com posição final) que constam no grid de largada."""
    largada = {r.get('driver_number'): r.get('position') for r in grid or [] if isinstance(r.get('position'), int)}
    return sorted(((largada[r['driver_number']] - r['position'], r['driver_number']) for r in resultados or []
                   if isinstance(r.get('position'), int) and r.get('driver_number') in largada), reverse=True)


def gabarito_da_sessao(tipo, resultados, pilotos_openf1, voltas, pilotos_bolao, grid=None):
    """Converte o resultado do OpenF1 nos campos do gabarito.

    resultados: registros de session_result · pilotos_openf1: {nº: registro de drivers}
    voltas: registros de laps (só usados na corrida principal) · pilotos_bolao: lista de nomes do app
    grid: registros de starting_grid (só usados na corrida principal).
    Devolve (valores, pendencias, avisos). Lança ResultadoIndisponivel se faltar o essencial.
    """
    converter = mapa_nomes_bolao(pilotos_bolao)
    valores, pendencias, avisos = {}, [], []

    def nome(numero, campo):
        convertido = converter(pilotos_openf1.get(numero, {}))
        if convertido is None:
            pendencias.append(f'{campo}: o piloto {_rotulo(numero, pilotos_openf1)} não está na lista do bolão; preencha manualmente.')
            return ''
        return convertido

    classificados = sorted((r for r in resultados or [] if isinstance(r.get('position'), int) and r.get('driver_number') is not None),
                           key=lambda r: r['position'])
    posicoes = [r['position'] for r in classificados]
    if 'Pole' in tipo:
        if not classificados or classificados[0]['position'] != 1:
            raise ResultadoIndisponivel('A classificação ainda não tem o 1º colocado publicado.')
        valores['Pole'] = nome(classificados[0]['driver_number'], 'Pole')
        return valores, pendencias, avisos

    quantos = 10 if tipo == 'Corrida Principal' else 8
    if posicoes[:quantos] != list(range(1, quantos + 1)):
        raise ResultadoIndisponivel(f'O resultado ainda não tem as {quantos} primeiras posições completas.')
    for registro in classificados[:quantos]:
        campo = f"P{registro['position']}"
        valores[campo] = nome(registro['driver_number'], campo)
    if tipo != 'Corrida Principal':
        return valores, pendencias, avisos

    tempos = [v for v in voltas or [] if isinstance(v.get('lap_duration'), (int, float)) and v['lap_duration'] > 0]
    if not tempos:
        valores['VoltaRapida'] = ''
        pendencias.append('Melhor volta: a fonte ainda não publicou os tempos de volta.')
    else:
        melhor = min(v['lap_duration'] for v in tempos)
        donos = {v['driver_number'] for v in tempos if v['lap_duration'] == melhor}
        if len(donos) == 1:
            valores['VoltaRapida'] = nome(donos.pop(), 'Melhor volta')
        else:
            valores['VoltaRapida'] = ''
            pendencias.append('Melhor volta: empate exato no tempo; confira manualmente.')

    valores['PrimeiroAbandono'] = ''
    nao_largaram = [r for r in resultados or [] if r.get('dns') and not r.get('dsq')]
    na_pista = sorted((r for r in resultados or [] if r.get('dnf') and not r.get('dns') and not r.get('dsq')),
                      key=lambda r: r.get('number_of_laps') or 0)
    primeiro_na_pista = ''
    if na_pista:
        menor = na_pista[0].get('number_of_laps') or 0
        empatados = [r for r in na_pista if (r.get('number_of_laps') or 0) == menor]
        siglas = ', '.join(_rotulo(r['driver_number'], pilotos_openf1) for r in empatados)
        primeiro_na_pista = (f'o 1º a abandonar na pista foi {siglas} (volta {menor})' if len(empatados) == 1
                             else f'na pista, {siglas} abandonaram na mesma volta ({menor})')
    if nao_largaram:
        # O critério para quem não largou variou nos gabaritos lançados à mão: a decisão fica com o organizador.
        siglas = ', '.join(_rotulo(r['driver_number'], pilotos_openf1) for r in nao_largaram)
        pendencias.append(f'1º abandono: {siglas} não largou; decida se conta como 1º abandono'
                          + (f' ({primeiro_na_pista}).' if primeiro_na_pista else '; ninguém abandonou na pista.'))
    elif not na_pista:
        pendencias.append(f'1º abandono: ninguém abandonou; confirme se o gabarito deve ser "{SEM_ABANDONO}".')
    elif len([r for r in na_pista if (r.get('number_of_laps') or 0) == (na_pista[0].get('number_of_laps') or 0)]) == 1:
        valores['PrimeiroAbandono'] = nome(na_pista[0]['driver_number'], '1º abandono')
    else:
        pendencias.append(f'1º abandono: {primeiro_na_pista}; escolha manualmente.')

    valores['MaisUltrapassagens'] = ''
    ganhos = mais_posicoes_ganhas(resultados, grid)
    if not ganhos:
        pendencias.append('Mais ultrapassagens: a fonte ainda não publicou o grid de largada; preencha manualmente.')
    else:
        maior = ganhos[0][0]
        lideres = [numero for ganho, numero in ganhos if ganho == maior]
        siglas = ', '.join(_rotulo(n, pilotos_openf1) for n in lideres)
        if maior <= 0:
            pendencias.append('Mais ultrapassagens: nenhum piloto classificado ganhou posições; decida manualmente.')
        elif len(lideres) == 1:
            valores['MaisUltrapassagens'] = nome(lideres[0], 'Mais ultrapassagens')
            avisos.append(f'Mais ultrapassagens: {siglas} ganhou {maior} posições da largada à chegada.')
        else:
            pendencias.append(f'Mais ultrapassagens: empate entre {siglas} (+{maior} posições cada); escolha manualmente.')
    return valores, pendencias, avisos


def _data(texto):
    return datetime.fromisoformat(str(texto).replace('Z', '+00:00'))


def localizar_sessao(gp, tipo, ano, reunioes=None, sessoes_por_evento=None):
    """Encontra o registro da sessão no OpenF1. Devolve None se o GP ou a sessão não existirem."""
    local = LOCAL_OPENF1.get(gp)
    nome_sessao = SESSAO_OPENF1.get(tipo)
    if not local or not nome_sessao:
        return None
    reunioes = reunioes if reunioes is not None else f1_dados._buscar_openf1('meetings', [('year', '=', int(ano))])
    candidatos = [r for r in reunioes if r.get('location') == local and 'Grand Prix' in str(r.get('meeting_name'))
                  and not r.get('is_cancelled')]
    if len(candidatos) != 1:
        return None
    chave = candidatos[0]['meeting_key']
    if sessoes_por_evento is not None and chave in sessoes_por_evento:
        sessoes = sessoes_por_evento[chave]
    else:
        sessoes = f1_dados._buscar_openf1('sessions', [('meeting_key', '=', chave)])
        if sessoes_por_evento is not None:
            sessoes_por_evento[chave] = sessoes
    encontradas = [s for s in sessoes if s.get('session_name') == nome_sessao]
    return encontradas[0] if len(encontradas) == 1 else None


def gps_recentes(reunioes, agora, janela=timedelta(days=10)):
    """GPs do bolão cujo fim de semana já começou e terminou há no máximo `janela` (ou ainda está em andamento)."""
    gp_por_local = {local: gp for gp, local in LOCAL_OPENF1.items()}
    saida = []
    for r in reunioes or []:
        gp = gp_por_local.get(r.get('location'))
        if not gp or r.get('is_cancelled') or 'Grand Prix' not in str(r.get('meeting_name')) or not r.get('date_start'):
            continue
        inicio = _data(r['date_start'])
        fim = _data(r['date_end']) if r.get('date_end') else inicio + timedelta(days=3)
        if inicio <= agora and fim >= agora - janela:
            saida.append(gp)
    return saida


def sessao_concluida(sessao, agora, espera=ESPERA_APOS_SESSAO):
    fim = sessao.get('date_end') or sessao.get('date_start')
    return bool(fim) and _data(fim) + espera <= agora


def buscar_gabarito(gp, tipo, ano, pilotos_bolao, agora, reunioes=None, sessoes_por_evento=None, exigir_espera=True):
    """Busca e converte o resultado de uma sessão. Lança ResultadoIndisponivel com o motivo."""
    if reunioes is None:
        reunioes = f1_dados._buscar_openf1('meetings', [('year', '=', int(ano))])
    sessoes_por_evento = {} if sessoes_por_evento is None else sessoes_por_evento
    sessao = localizar_sessao(gp, tipo, ano, reunioes, sessoes_por_evento)
    if sessao is None:
        raise ResultadoIndisponivel('Sessão não encontrada no OpenF1 para este GP.')
    if not sessao_concluida(sessao, agora, ESPERA_APOS_SESSAO if exigir_espera else timedelta(0)):
        raise ResultadoIndisponivel('A sessão ainda não terminou (ou terminou há menos de 2 horas).')
    chave = sessao['session_key']
    resultados = f1_dados._buscar_openf1('session_result', [('session_key', '=', chave)])
    if not resultados:
        raise ResultadoIndisponivel('A fonte ainda não publicou o resultado desta sessão.')
    pilotos_openf1 = {r['driver_number']: r for r in f1_dados._buscar_openf1('drivers', [('session_key', '=', chave)])
                      if r.get('driver_number') is not None}
    voltas, grid = [], []
    if tipo == 'Corrida Principal':
        voltas = f1_dados._buscar_openf1('laps', [('session_key', '=', chave)])
        classificacao = localizar_sessao(gp, CLASSIFICACAO_DO_GRID[tipo], ano, reunioes, sessoes_por_evento)
        if classificacao is not None:
            grid = f1_dados._buscar_openf1('starting_grid', [('session_key', '=', classificacao['session_key'])])
    valores, pendencias, avisos = gabarito_da_sessao(tipo, resultados, pilotos_openf1, voltas, pilotos_bolao, grid)
    return {'valores': valores, 'pendencias': pendencias, 'avisos': avisos, 'session_key': chave,
            'fim': sessao.get('date_end')}
