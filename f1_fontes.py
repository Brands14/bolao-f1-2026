"""Consultas ao OpenF1 guardadas em cache pelo Streamlit.

Cada função devolve dados já reduzidos; nada de volume grande fica em memória.
"""
import pandas as pd
import streamlit as st

from f1_dados import (_buscar_openf1, diferenca_lider_por_volta_f1, janela_volta_f1, posicoes_por_volta_f1,
                      preparar_telemetria_f1)


@st.cache_data(ttl=900, max_entries=96, show_spinner=False)
def openf1_sessao(endpoint, session_key, filtros_extra=()):
    filtros = [('session_key', '=', int(session_key))] + [tuple(f) for f in filtros_extra]
    return _buscar_openf1(endpoint, filtros)


@st.cache_data(ttl=900, max_entries=24, show_spinner=False)
def posicoes_por_volta_openf1(session_key):
    voltas = openf1_sessao('laps', session_key)
    posicoes = _buscar_openf1('position', [('session_key', '=', int(session_key))])
    return posicoes_por_volta_f1(posicoes, voltas)


@st.cache_data(ttl=900, max_entries=24, show_spinner=False)
def diferenca_lider_por_volta_openf1(session_key):
    voltas = openf1_sessao('laps', session_key)
    intervalos = _buscar_openf1('intervals', [('session_key', '=', int(session_key))], limite_bytes=24 * 1024 * 1024, timeout=45)
    return diferenca_lider_por_volta_f1(intervalos, voltas)


@st.cache_data(ttl=900, max_entries=48, show_spinner=False)
def telemetria_volta_openf1(session_key, numero, volta):
    janela = janela_volta_f1(openf1_sessao('laps', session_key), numero, volta)
    if not janela:
        return {'car': pd.DataFrame(), 'loc': pd.DataFrame()}
    filtros = [('session_key', '=', int(session_key)), ('driver_number', '=', int(numero)),
               ('date', '>=', janela[0]), ('date', '<=', janela[1])]
    return preparar_telemetria_f1(_buscar_openf1('car_data', filtros), _buscar_openf1('location', filtros), janela[0])


def limpar_cache_f1():
    """Esquece as consultas guardadas (usado pelo botão "Consultar atualização da F1")."""
    for funcao in (openf1_sessao, posicoes_por_volta_openf1, diferenca_lider_por_volta_openf1, telemetria_volta_openf1):
        funcao.clear()
