"""Telas da central Fórmula 1 (OpenF1): uma função por seção.

Cada seção só consulta a fonte quando é escolhida, para respeitar o limite gratuito do OpenF1.
"""
import pandas as pd
import streamlit as st

from f1_dados import (LimiteOpenF1, _info_piloto_f1, _inteiro_f1, _num_f1, _trocar_colunas_por_sigla_f1,
                      alinhar_por_distancia_f1, cores_graficos_f1, dados_gp_f1, dominios_mapa_f1,
                      estrategia_texto_f1, evolucao_voltas_f1, mapa_pilotos_f1, ranking_pit_stops_f1,
                      resumo_clima_f1, resumo_voltas_f1, tabela_campeonato_equipes_f1, tabela_campeonato_pilotos_f1,
                      tabela_controle_prova_f1, tabela_grid_f1, tabela_pit_stops_f1, tabela_radio_f1,
                      tabela_ultrapassagens_f1, tabela_voltas_piloto_f1, tempo_sessao_f1, voltas_por_pneu_f1)
from f1_fontes import (diferenca_lider_por_volta_openf1, grid_de_largada_openf1, openf1_sessao, posicoes_por_volta_openf1,
                      telemetria_volta_openf1)


# ── interface: seções da sessão (cada uma só consulta a fonte quando escolhida) ──
SECOES_SESSAO_F1 = ['Resultado', 'Voltas e setores', 'Estratégia e pit stops', 'Posições e intervalos', 'Ultrapassagens',
                    'Controle de prova', 'Clima', 'Rádio das equipes', 'Telemetria e mapa', 'Grid de largada',
                    'Campeonato', 'Pilotos da sessão']
AVISO_FONTE_F1 = 'Fonte gratuita (OpenF1): dados de sessões já encerradas; podem demorar a aparecer depois da bandeirada.'


def _grafico_linhas_f1(df, cores=None, altura=280):
    if df is None or df.empty:
        st.info('Sem dados suficientes para o gráfico.')
        return
    try:
        if cores and len(cores) == len(df.columns):
            st.line_chart(df, color=cores, height=altura)
        else:
            st.line_chart(df, height=altura)
    except Exception:   # versões antigas do Streamlit não aceitam color/height
        st.line_chart(df)


def _sessao_com_dados_f1(sk, endpoint):
    dados = openf1_sessao(endpoint, sk)
    if not dados:
        st.info('A fonte ainda não publicou estes dados para a sessão. Tente de novo mais tarde.')
    return dados


def _secao_voltas_f1(sk, nome, mapa, pilotos):
    voltas = _sessao_com_dados_f1(sk, 'laps')
    if not voltas:
        return
    resumo, recordes = resumo_voltas_f1(voltas, mapa)
    st.dataframe(resumo, hide_index=True, use_container_width=True)
    st.caption('🟣 = melhor da sessão. Volta ideal = soma dos melhores setores de cada piloto. Vel. máx. = velocidade na reta (speed trap).')
    colunas = st.columns(3)
    if 'tempo' in recordes:
        colunas[0].metric('Volta mais rápida', tempo_sessao_f1(recordes['tempo']['valor']), recordes['tempo']['sigla'], delta_color='off')
    if 'vmax' in recordes:
        colunas[1].metric('Maior velocidade', f"{recordes['vmax']['valor']:.0f} km/h", recordes['vmax']['sigla'], delta_color='off')
    st.markdown('**Evolução do tempo de volta**')
    numeros = [int(n) for n in pd.to_numeric(pd.DataFrame(voltas)['driver_number'], errors='coerce').dropna().unique()]
    siglas = {_info_piloto_f1(mapa, n)['sigla']: n for n in numeros}
    ordem = [s for s in resumo['Piloto']] if not resumo.empty else list(siglas)
    escolha = st.multiselect('Pilotos no gráfico', ordem, default=ordem[:3], key=f'f1_evolucao_{sk}')
    escolhidos = [siglas[s] for s in escolha if s in siglas]
    _grafico_linhas_f1(evolucao_voltas_f1(voltas, mapa, escolhidos), cores_graficos_f1(escolhidos, mapa))
    st.caption('Voltas acima de 107% da melhor do piloto (box, safety car, erros) ficam fora para o gráfico não distorcer.')
    with st.expander('Todas as voltas de um piloto'):
        sigla = st.selectbox('Piloto', ordem, key=f'f1_voltas_piloto_{sk}')
        if sigla in siglas:
            st.dataframe(tabela_voltas_piloto_f1(voltas, siglas[sigla]), hide_index=True, use_container_width=True)


def _secao_estrategia_f1(sk, nome, mapa, pilotos):
    stints = _sessao_com_dados_f1(sk, 'stints')
    if not stints:
        return
    try:
        voltas = openf1_sessao('laps', sk)
    except (OSError, ValueError):
        voltas = []
    try:
        resultados = openf1_sessao('session_result', sk)
    except (OSError, ValueError):
        resultados = []
    finais = {_inteiro_f1(r.get('driver_number')): r.get('number_of_laps') for r in resultados}
    vp = voltas_por_pneu_f1(stints, voltas, finais)
    estrategia = estrategia_texto_f1(vp, mapa)
    st.markdown('**Estratégia de pneus**')
    st.dataframe(estrategia, hide_index=True, use_container_width=True)
    st.caption('🔴 macio · 🟡 médio · ⚪ duro · 🟢 intermediário · 🔵 chuva · │ = parada nos boxes.')
    st.markdown('**Pit stops**')
    tabela = tabela_pit_stops_f1(openf1_sessao('pit', sk), mapa)
    if tabela.empty:
        st.info('A fonte não registrou passagens pelos boxes nesta sessão.')
        return
    st.dataframe(tabela, hide_index=True, use_container_width=True)
    melhores, equipes = ranking_pit_stops_f1(tabela)
    c1, c2 = st.columns(2)
    with c1:
        st.markdown('**Paradas mais rápidas**')
        st.dataframe(melhores, hide_index=True, use_container_width=True)
    with c2:
        st.markdown('**Média por equipe**')
        st.dataframe(equipes, hide_index=True, use_container_width=True)
    st.caption('Parado = tempo com o carro parado (disponível a partir do GP dos EUA de 2024); Tempo no box = passagem completa pela via dos boxes.')


def _grafico_posicoes_f1(df, mapa):
    try:
        import altair as alt
        longo = df.reset_index().melt(id_vars='lap_number', var_name='Piloto', value_name='Posição').dropna()
        grafico = alt.Chart(longo).mark_line().encode(
            x=alt.X('lap_number:Q', title='Volta'), y=alt.Y('Posição:Q', scale=alt.Scale(reverse=True, domain=[1, 20]), title='Posição'),
            color=alt.Color('Piloto:N'), tooltip=['Piloto', 'lap_number', 'Posição'])
        st.altair_chart(grafico, use_container_width=True)
    except Exception:   # sem altair: mostra a tabela
        st.dataframe(df, use_container_width=True)


def _secao_posicoes_f1(sk, nome, mapa, pilotos):
    if nome not in ('Race', 'Sprint'):
        st.info('Posições por volta e intervalos existem para corrida e sprint.')
        return
    larga = _trocar_colunas_por_sigla_f1(posicoes_por_volta_openf1(sk), mapa)
    if larga.empty:
        st.info('A fonte ainda não publicou as posições desta sessão.')
        return
    st.markdown('**Posição ao fim de cada volta**')
    _grafico_posicoes_f1(larga, mapa)
    with st.expander('Tabela: posição por volta'):
        st.dataframe(larga.astype('Int64'), use_container_width=True)
    if st.checkbox('Carregar diferença para o líder (dado pesado: pode levar alguns segundos)', key=f'f1_intervalos_{sk}'):
        diferenca = _trocar_colunas_por_sigla_f1(diferenca_lider_por_volta_openf1(sk), mapa)
        if diferenca.empty:
            st.info('A fonte não publicou intervalos para esta sessão.')
        else:
            escolha = st.multiselect('Pilotos no gráfico', list(diferenca.columns), default=list(diferenca.columns)[:4], key=f'f1_dif_{sk}')
            _grafico_linhas_f1(diferenca[escolha] if escolha else pd.DataFrame())
            st.caption('Segundos atrás do líder ao fim de cada volta. Pilotos já ultrapassados em voltas pelo líder não têm valor em segundos.')


def _secao_ultrapassagens_f1(sk, nome, mapa, pilotos):
    dados = _sessao_com_dados_f1(sk, 'overtakes')
    if not dados:
        return
    lista, ranking = tabela_ultrapassagens_f1(dados, openf1_sessao('laps', sk), mapa)
    c1, c2 = st.columns(2)
    c1.metric('Ultrapassagens registradas', len(lista))
    st.markdown('**Quem mais ultrapassou**')
    st.dataframe(ranking, hide_index=True, use_container_width=True)
    with st.expander('Lista completa'):
        st.dataframe(lista, hide_index=True, use_container_width=True)
    st.caption('Dado experimental da fonte: a volta é estimada pelo horário e pode haver ultrapassagens não detectadas.')


def _secao_controle_f1(sk, nome, mapa, pilotos):
    dados = _sessao_com_dados_f1(sk, 'race_control')
    if not dados:
        return
    tabela, resumo = tabela_controle_prova_f1(dados, mapa)
    chaves = list(resumo)
    for i in range(0, len(chaves), 3):
        for coluna, chave in zip(st.columns(3), chaves[i:i + 3]):
            coluna.metric(chave, resumo[chave])
    categorias = sorted(c for c in tabela['Categoria'].unique() if c)
    escolha = st.multiselect('Filtrar por categoria', categorias, key=f'f1_rc_cat_{sk}')
    st.dataframe(tabela[tabela['Categoria'].isin(escolha)] if escolha else tabela, hide_index=True, use_container_width=True)
    st.caption('Mensagens oficiais da direção de prova, no idioma original (inglês).')


def _secao_clima_f1(sk, nome, mapa, pilotos):
    dados = _sessao_com_dados_f1(sk, 'weather')
    if not dados:
        return
    resumo, series = resumo_clima_f1(dados)
    if not resumo:
        st.info('Sem registros de clima.')
        return
    c = st.columns(3)
    c[0].metric('Ar (média)', f"{resumo['ar_media']:.1f} °C")
    c[1].metric('Pista (média / máx.)', f"{resumo['pista_media']:.1f} / {resumo['pista_max']:.1f} °C")
    c[2].metric('Umidade (média)', f"{resumo['umidade_media']:.0f}%")
    c = st.columns(2)
    c[0].metric('Vento máximo', f"{resumo['vento_max']:.1f} m/s")
    c[1].metric('Minutos com chuva', resumo['minutos_chuva'])
    st.markdown('**Temperaturas**')
    _grafico_linhas_f1(series[[x for x in ('Ar (°C)', 'Pista (°C)') if x in series]])
    st.markdown('**Umidade e vento**')
    _grafico_linhas_f1(series[[x for x in ('Umidade (%)', 'Vento (m/s)') if x in series]])
    st.caption('Horário de Brasília; a fonte registra aproximadamente uma leitura por minuto.')


def _secao_radio_f1(sk, nome, mapa, pilotos):
    dados = _sessao_com_dados_f1(sk, 'team_radio')
    if not dados:
        return
    itens = tabela_radio_f1(dados, mapa)
    if not itens:
        st.info('Nenhuma gravação publicada.')
        return
    siglas = sorted({i['sigla'] for i in itens})
    escolha = st.selectbox('Piloto', ['Todos'] + siglas, key=f'f1_radio_piloto_{sk}')
    itens = [i for i in itens if escolha == 'Todos' or i['sigla'] == escolha]
    limite = st.slider('Quantas gravações mostrar', 5, 50, 10, key=f'f1_radio_n_{sk}')
    st.caption(f'{len(itens)} gravações. Mostrando as {min(limite, len(itens))} primeiras, em ordem cronológica.')
    for i in itens[:limite]:
        st.markdown(f"**{i['sigla']}** · {i['nome']} · {i['hora']}")
        st.audio(i['url'])
    st.caption('Áudios da transmissão oficial; podem ficar indisponíveis conforme a fonte.')


def _secao_telemetria_f1(sk, nome, mapa, pilotos):
    voltas = _sessao_com_dados_f1(sk, 'laps')
    if not voltas:
        return
    resumo, _ = resumo_voltas_f1(voltas, mapa)
    siglas = {_info_piloto_f1(mapa, n)['sigla']: n for n in
              [int(x) for x in pd.to_numeric(pd.DataFrame(voltas)['driver_number'], errors='coerce').dropna().unique()]}
    ordem = list(resumo['Piloto']) if not resumo.empty else list(siglas)
    st.caption('Telemetria de uma volta por piloto (cerca de 3,7 leituras por segundo). Escolha até dois pilotos para comparar.')
    c1, c2 = st.columns(2)
    escolhas = {}
    for coluna, rotulo, extra in ((c1, 'Piloto 1', False), (c2, 'Piloto 2 (opcional)', True)):
        with coluna:
            sigla = st.selectbox(rotulo, (['—'] if extra else []) + ordem, key=f'f1_tel_p_{sk}_{int(extra)}')
            if sigla in siglas:
                df = pd.DataFrame(voltas)
                df = df[pd.to_numeric(df['driver_number'], errors='coerce') == siglas[sigla]]
                df = df.assign(t=_num_f1(df, 'lap_duration'), n=_num_f1(df, 'lap_number')).dropna(subset=['t', 'n']).sort_values('n')
                opcoes = [int(n) for n in df['n']]
                if not opcoes:
                    continue
                melhor = int(df.loc[df['t'].idxmin(), 'n'])
                tempos = dict(zip(df['n'].astype(int), df['t']))
                volta = st.selectbox('Volta', opcoes, index=opcoes.index(melhor), key=f'f1_tel_v_{sk}_{int(extra)}',
                                     format_func=lambda n, tempos=tempos, melhor=melhor: f"{n} · {tempo_sessao_f1(tempos[n])}" + (' (mais rápida)' if n == melhor else ''))
                escolhas[sigla] = (siglas[sigla], volta)
    if not escolhas:
        return
    telemetrias, trajetorias = {}, {}
    for sigla, (numero, volta) in escolhas.items():
        pacote = telemetria_volta_openf1(sk, numero, volta)
        rotulo = f'{sigla} (V{volta})'
        telemetrias[rotulo], trajetorias[rotulo] = pacote['car'], pacote['loc']
    canais, delta = alinhar_por_distancia_f1(telemetrias)
    if not canais:
        st.info('A fonte não publicou telemetria para esta volta.')
    else:
        cores = cores_graficos_f1([escolhas[s][0] for s in escolhas], mapa)
        for titulo, canal in (('Velocidade (km/h)', 'speed'), ('Acelerador (%)', 'throttle'), ('Freio (100 = acionado)', 'brake'),
                              ('Marcha', 'n_gear'), ('Rotação (rpm)', 'rpm')):
            st.markdown(f'**{titulo}**')
            _grafico_linhas_f1(canais[canal], cores, altura=200)
        if not delta.empty:
            st.markdown('**Diferença de tempo ao longo da volta**')
            _grafico_linhas_f1(delta, altura=200)
            st.caption('Positivo = o primeiro piloto está à frente. Distância estimada pela integração da velocidade (aproximada).')
        drs = {r: float((t['drs'] >= 10).mean() * 100) for r, t in telemetrias.items() if t['drs'].notna().any()}
        if drs:
            st.caption('DRS ativo: ' + ' · '.join(f'{r} {p:.0f}% da volta' for r, p in drs.items()))
    st.markdown('**Mapa do traçado**')
    dominios = dominios_mapa_f1(list(trajetorias.values()))
    if dominios is None:
        st.info('A fonte não publicou a posição dos carros para esta volta.')
        return
    try:
        import altair as alt
        longo = pd.concat([t.assign(Volta=r) for r, t in trajetorias.items() if len(t)])
        mapa_grafico = alt.Chart(longo).mark_line(strokeWidth=3).encode(
            x=alt.X('x:Q', scale=alt.Scale(domain=dominios[0]), axis=None), y=alt.Y('y:Q', scale=alt.Scale(domain=dominios[1]), axis=None),
            color=alt.Color('Volta:N'), order='t:Q').properties(width=340, height=340)
        st.altair_chart(mapa_grafico)
    except Exception:
        st.scatter_chart(pd.concat([t.assign(Volta=r) for r, t in trajetorias.items() if len(t)]), x='x', y='y', color='Volta')


def _secao_grid_f1(sk, nome, mapa, pilotos, meeting_key=None):
    if nome not in ('Race', 'Sprint'):
        st.info('O grid de largada existe para corrida e sprint.')
        return
    dados = grid_de_largada_openf1(meeting_key, nome)
    if not dados:
        st.info('A fonte ainda não publicou o grid de largada desta sessão. Tente de novo mais tarde.')
        return
    st.dataframe(tabela_grid_f1(dados, openf1_sessao('session_result', sk), mapa), hide_index=True, use_container_width=True)
    st.caption('▲ ganhou posições em relação à largada · ▼ perdeu. Volta da classificação conforme a fonte.')


def _secao_campeonato_f1(sk, nome, mapa, pilotos):
    if nome not in ('Race', 'Sprint'):
        st.info('A atualização do campeonato é publicada após corrida e sprint.')
        return
    pilotos_camp = openf1_sessao('championship_drivers', sk)
    equipes_camp = openf1_sessao('championship_teams', sk)
    if not pilotos_camp and not equipes_camp:
        st.info('A fonte ainda não publicou o campeonato para esta sessão.')
        return
    st.markdown('**Pilotos**')
    st.dataframe(tabela_campeonato_pilotos_f1(pilotos_camp, mapa), hide_index=True, use_container_width=True)
    st.markdown('**Construtores**')
    st.dataframe(tabela_campeonato_equipes_f1(equipes_camp), hide_index=True, use_container_width=True)
    st.caption('Pontos após esta sessão e quanto cada um somou nela. Recurso em fase beta na fonte; pode divergir da classificação oficial.')


def _secao_pilotos_f1(sk, nome, mapa, pilotos):
    if not mapa:
        st.info('A fonte não publicou o cadastro de pilotos desta sessão.')
        return
    itens = sorted(mapa.items(), key=lambda kv: (kv[1]['equipe'], kv[0]))
    for i in range(0, len(itens), 4):
        for coluna, (numero, info) in zip(st.columns(4), itens[i:i + 4]):
            with coluna:
                if info['foto']:
                    st.image(info['foto'], width=90)
                st.markdown(f"**#{numero} {info['sigla']}**")
                st.caption(f"{info['nome']} · {info['equipe']}")


_SECOES_F1 = {'Voltas e setores': _secao_voltas_f1, 'Estratégia e pit stops': _secao_estrategia_f1,
              'Posições e intervalos': _secao_posicoes_f1, 'Ultrapassagens': _secao_ultrapassagens_f1,
              'Controle de prova': _secao_controle_f1, 'Clima': _secao_clima_f1, 'Rádio das equipes': _secao_radio_f1,
              'Telemetria e mapa': _secao_telemetria_f1, 'Grid de largada': _secao_grid_f1,
              'Campeonato': _secao_campeonato_f1, 'Pilotos da sessão': _secao_pilotos_f1}


def tela_secao_f1(secao, sessao):
    """Executa uma seção da sessão escolhida; só ela consulta o OpenF1."""
    sk, nome = sessao['session_key'], sessao['session_name']
    try:
        try:
            pilotos = openf1_sessao('drivers', sk)
        except LimiteOpenF1:
            raise
        except (OSError, ValueError):
            pilotos = []
        st.caption(AVISO_FONTE_F1)
        if secao == 'Grid de largada':   # o grid mora na classificação do mesmo evento
            _secao_grid_f1(sk, nome, mapa_pilotos_f1(pilotos), pilotos, sessao.get('meeting_key'))
        else:
            _SECOES_F1[secao](sk, nome, mapa_pilotos_f1(pilotos), pilotos)
    except LimiteOpenF1 as erro:
        st.warning(str(erro))
    except (OSError, ValueError, KeyError, TypeError):
        st.warning('O OpenF1 não respondeu ou trouxe dados incompletos para esta seção. Tente novamente em instantes.')


def cabecalho_gp_f1(gp):
    d = dados_gp_f1(gp)
    if not any(d[k] for k in ('oficial', 'circuito', 'imagem')):
        return
    with st.expander('Sobre o GP e o circuito'):
        c1, c2 = st.columns([2, 3])
        with c1:
            if d['imagem']:
                st.image(d['imagem'], use_container_width=True)
        with c2:
            if d['oficial']:
                st.markdown(f"**{d['oficial']}**")
            linhas = [('Circuito', d['circuito']), ('Local', d['local']), ('País', d['pais']), ('Tipo', d['tipo']), ('Fuso do local', d['fuso'])]
            for rotulo, valor in linhas:
                if valor:
                    st.write(f'{rotulo}: {valor}')
            if d['info']:
                st.markdown(f"[Mapa e dados do circuito]({d['info']})")
