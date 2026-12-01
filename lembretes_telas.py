"""Telas do painel do administrador para os lembretes de palpites (e-mail e WhatsApp)."""
import pandas as pd
import streamlit as st

from lembretes import (ctx, ANTECEDENCIA_LEMBRETE, ANTECEDENCIA_WHATSAPP, ARQUIVO_EMAIL_LEMBRETES,
                       ARQUIVO_WHATSAPP_LEMBRETES, LIMITE_TESTE_WHATSAPP, MODELO_WHATSAPP_TEXTO,
                       _telefones_whatsapp, enviar_lembretes, enviar_lembretes_whatsapp, link_whatsapp_contato,
                       link_whatsapp_texto, mensagem_individual_whatsapp, montar_mensagem_grupo_whatsapp,
                       normalizar_telefone_whatsapp, palpiteiros_pendentes, preparar_lembretes,
                       preparar_lembretes_whatsapp, testar_conexao_whatsapp)


def admin_lembretes():
    st.subheader('Lembretes de palpites por e-mail')
    st.write('Selecione a sessão e envie um aviso para quem ainda não palpitou. O botão envia imediatamente durante os 30 minutos finais antes do fechamento.')
    st.caption('O administrador precisa abrir este painel e clicar para enviar. O fechamento ocorre um minuto antes do início da sessão.')
    if ctx.BLOQUEAR_EMAILS_PALPITEIROS:
        st.info('Modo de testes ativo. Todos os lembretes chegam somente a '+ctx.EMAIL_ADMIN+'. Você pode testar uma sessão aberta antes da janela de 30 minutos.')
    try:
        palpites,_=ctx.ler_dados(ctx.ARQUIVO_DADOS)
        gabaritos,_=ctx.ler_dados(ctx.ARQUIVO_GABARITOS)
        gps=ctx.gps_disponiveis_palpite(gabaritos)
        if not gps:
            st.info('Não há sessões abertas com horário cadastrado.')
            return
        gp=st.selectbox('GP do lembrete',gps,key='lembrete_gp')
        tipos=[t for t in ctx.sessoes_disponiveis(gp) if ctx.estado_prazo_palpite(gp,t,gabaritos)['aberto']]
        tipo=st.selectbox('Sessão do lembrete',tipos,key='lembrete_tipo')
        prazo,tarefas,sem_email=preparar_lembretes(palpites,gabaritos,gp,tipo)
        st.write(f"Janela de envio: {prazo['limite']-ANTECEDENCIA_LEMBRETE:%d/%m/%Y %H:%M:%S} até antes de {prazo['limite']:%H:%M:%S} (Brasília).")
        if sem_email:
            st.warning('Sem e-mail válido cadastrado: '+', '.join(sem_email))
        st.write(f'{len(tarefas)} palpiteiros ainda sem palpite e com e-mail cadastrado.')
        if tarefas:
            st.dataframe(pd.DataFrame(tarefas)[['Usuario','Email']].rename(columns={'Usuario':'Palpiteiro','Email':'Destino do envio'}),use_container_width=True,hide_index=True)
        controle,_=ctx.ler_dados(ARQUIVO_EMAIL_LEMBRETES)
        if not controle.empty:
            st.dataframe(controle.loc[(controle['GP']==gp)&(controle['Tipo']==tipo),
                         ['Usuario','Modo','Estado','Atualizado_em']],use_container_width=True,hide_index=True)
        st.caption('Aceito significa aceito pelo Brevo. Verificar ou Em envio requer conferência nos logs e bloqueia novas tentativas. Cada pessoa recebe no máximo um aviso por sessão, horário de fechamento e modo de envio.')
        janela=prazo['aberto'] and (ctx.BLOQUEAR_EMAILS_PALPITEIROS or ctx.agora_brasilia()>=prazo['limite']-ANTECEDENCIA_LEMBRETE)
        if not janela:
            st.info('O botão será liberado nos 30 minutos finais. Atualize o painel quando chegar o horário.')
        if st.button('Enviar lembretes agora',key='enviar_lembretes',disabled=not tarefas or not janela or not ctx.BREVO_API_KEY):
            with st.spinner('Conferindo os palpites e enviando lembretes…'):
                resumo=enviar_lembretes(gp,tipo)
            if resumo['erro']:
                st.error(resumo['erro'])
            st.info(f"Aceitos pelo Brevo: {resumo['aceitos']}. Para conferir: {resumo['verificar']}. Já reservados/avisados: {resumo['ignorados']}. Cancelados por palpite enviado ou sessão fechada: {resumo['cancelados']}.")
    except (OSError,ValueError,KeyError,TypeError,RuntimeError):
        st.error('Não foi possível carregar o painel. Confira os dados e tente novamente.')


def _admin_whatsapp_api():
    st.markdown('**Envio automático pela API oficial da Meta**')
    st.warning('Em testes e travado. Com o número de teste da Meta (EUA) o envio para números do Brasil é recusado com o erro 130497; é preciso um número brasileiro registrado.')
    configurado = bool(ctx.WHATSAPP_TOKEN and ctx.WHATSAPP_PHONE_ID)
    if ctx.BLOQUEAR_WHATSAPP_PALPITEIROS:
        st.info(f'Modo de testes ativo. Nenhuma mensagem chega aos participantes: os avisos vão somente ao número do administrador, no máximo {LIMITE_TESTE_WHATSAPP} por envio.')
    if not configurado:
        st.warning('Defina WHATSAPP_TOKEN e WHATSAPP_PHONE_ID nas variáveis de ambiente para habilitar os envios.')
    if not normalizar_telefone_whatsapp(ctx.WHATSAPP_NUMERO_ADMIN):
        st.warning('Defina WHATSAPP_NUMERO_ADMIN com DDI e DDD, por exemplo 5562999999999.')
    st.caption(f'Modelo: {ctx.WHATSAPP_MODELO} · idioma: {ctx.WHATSAPP_IDIOMA} · API {ctx.WHATSAPP_API_VERSAO}')
    with st.expander('Texto do modelo para cadastrar na Meta'):
        st.code(MODELO_WHATSAPP_TEXTO, language=None)
        st.caption('Categoria: Utilidade · Idioma: Português (BR) · Nome sugerido: lembrete_palpite. '
                   'Exemplos das variáveis: Fulano · Abu Dhabi (Corrida Principal) · 06/12 às 09:59 · https://bolao-f1-2026.onrender.com/')
    if st.button('Testar conexão (mensagem ao administrador)', key='whatsapp_testar', disabled=not configurado):
        estado, detalhe = testar_conexao_whatsapp()
        if estado == 'Aceito':
            st.success('Pedido aceito pela Meta. Confirme se a mensagem chegou no WhatsApp do administrador: falhas de entrega (como o erro 130497) só aparecem depois, no painel da Meta.')
        else:
            st.error('A Meta não aceitou o envio.' + (f' {detalhe}' if detalhe else ''))
    try:
        palpites, _ = ctx.ler_dados(ctx.ARQUIVO_DADOS)
        gabaritos, _ = ctx.ler_dados(ctx.ARQUIVO_GABARITOS)
        gps = ctx.gps_disponiveis_palpite(gabaritos)
        if not gps:
            st.info('Não há sessões abertas com horário cadastrado.')
            return
        gp = st.selectbox('GP do lembrete', gps, key='wa_lembrete_gp')
        tipos = [t for t in ctx.sessoes_disponiveis(gp) if ctx.estado_prazo_palpite(gp, t, gabaritos)['aberto']]
        if not tipos:
            st.info('Não há sessões abertas neste GP.')
            return
        tipo = st.selectbox('Sessão do lembrete', tipos, key='wa_lembrete_tipo')
        prazo, tarefas, sem_telefone = preparar_lembretes_whatsapp(palpites, gabaritos, gp, tipo)
        st.write(f"Janela de envio aos participantes: {prazo['limite'] - ANTECEDENCIA_WHATSAPP:%d/%m/%Y %H:%M:%S} até antes de {prazo['limite']:%H:%M:%S} (Brasília).")
        if sem_telefone:
            st.warning('Sem telefone válido cadastrado: ' + ', '.join(sem_telefone))
        st.write(f'{len(tarefas)} palpiteiros ainda sem palpite e com telefone para envio.')
        if tarefas:
            st.dataframe(pd.DataFrame([{'Palpiteiro': t['Usuario'], 'Destino do envio': '••••' + t['Telefone'][-4:]} for t in tarefas]),
                         use_container_width=True, hide_index=True)
        controle, _ = ctx.ler_dados(ARQUIVO_WHATSAPP_LEMBRETES)
        if not controle.empty:
            st.dataframe(controle.loc[(controle['GP'] == gp) & (controle['Tipo'] == tipo),
                                      ['Usuario', 'Modo', 'Estado', 'Atualizado_em']], use_container_width=True, hide_index=True)
        st.caption('Aceito significa aceito pela Meta, não confirma a entrega. Recusado permite nova tentativa. Verificar ou Em envio bloqueia novas tentativas até conferência no painel da Meta.')
        janela = prazo['aberto'] and (ctx.BLOQUEAR_WHATSAPP_PALPITEIROS or ctx.agora_brasilia() >= prazo['limite'] - ANTECEDENCIA_WHATSAPP)
        if not janela:
            st.info('O botão será liberado nos 15 minutos finais. Atualize o painel quando chegar o horário.')
        if st.button('Enviar lembretes agora', key='enviar_lembretes_whatsapp', disabled=not tarefas or not janela or not configurado):
            with st.spinner('Conferindo os palpites e enviando lembretes…'):
                resumo = enviar_lembretes_whatsapp(gp, tipo)
            if resumo['erro']:
                st.error(resumo['erro'])
            st.info(f"Aceitos pela Meta: {resumo['aceitos']}. Recusados: {resumo['recusados']}. Para conferir: {resumo['verificar']}. "
                    f"Já reservados: {resumo['ignorados']}. Cancelados (palpitaram ou sessão fechada): {resumo['cancelados']}."
                    + (f" Fora do limite de teste: {resumo['limitados']}." if resumo['limitados'] else ''))
            for detalhe in resumo['detalhes']:
                st.caption(detalhe)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError):
        st.error('Não foi possível carregar o painel. Confira os dados e tente novamente.')


def admin_lembretes_grupo_whatsapp():
    st.subheader('Mensagem pronta para o grupo do WhatsApp')
    st.caption('Não depende de nenhuma integração: o app lista quem ainda não palpitou e monta o texto. Copie e cole no grupo, ou abra direto no WhatsApp.')
    try:
        palpites, _ = ctx.ler_dados(ctx.ARQUIVO_DADOS)
        gabaritos, _ = ctx.ler_dados(ctx.ARQUIVO_GABARITOS)
        gps = ctx.gps_disponiveis_palpite(gabaritos)
        if not gps:
            st.info('Não há sessões abertas com horário cadastrado.')
            return
        gp = st.selectbox('GP', gps, key='wa_grupo_gp')
        tipos = [t for t in ctx.sessoes_disponiveis(gp) if ctx.estado_prazo_palpite(gp, t, gabaritos)['aberto']]
        if not tipos:
            st.info('Não há sessões abertas neste GP.')
            return
        tipo = st.selectbox('Sessão', tipos, key='wa_grupo_tipo')
        prazo = ctx.estado_prazo_palpite(gp, tipo, gabaritos)
        pendentes = palpiteiros_pendentes(palpites, gp, tipo)
        mensagem = montar_mensagem_grupo_whatsapp(gp, tipo, prazo['limite'], pendentes)
        if not mensagem:
            st.success('Todos os palpiteiros já enviaram o palpite desta sessão.')
            return
        st.write(f'{len(pendentes)} de {len(ctx.participantes)} palpiteiros ainda sem palpite.')
        st.code(mensagem, language=None)
        st.markdown(f'[📲 Abrir no WhatsApp e escolher o grupo]({link_whatsapp_texto(mensagem)})')
        st.caption('O botão de copiar fica no canto do quadro. Os dados podem levar até 20 segundos para refletir um palpite recém-enviado; confira antes de mandar. Nos 30 minutos finais o título muda para "ÚLTIMOS MINUTOS".')
        st.markdown('**Avisar individualmente quem ainda não palpitou**')
        minutos = max(0, int((prazo['limite'] - ctx.agora_brasilia()).total_seconds() // 60))
        st.caption(f'Faltam {minutos} min para o fechamento. O ideal é avisar nos últimos 15 minutos. Cada botão abre a conversa direta com a pessoa, já com a mensagem pronta.')
        telefones = _telefones_whatsapp()
        if not telefones:
            st.info('Para habilitar os botões individuais, cadastre a variável TELEFONES_WHATSAPP no Render (nome do palpiteiro e telefone com DDD).')
        com_telefone, sem_telefone = [], []
        for nome in pendentes:
            link = link_whatsapp_contato(telefones.get(nome), mensagem_individual_whatsapp(nome, gp, tipo, prazo['limite']))
            (com_telefone if link else sem_telefone).append((nome, link))
        for nome, link in com_telefone:
            st.markdown(f'• {nome} — [📲 Avisar no WhatsApp]({link})')
        if telefones and sem_telefone:
            st.warning('Sem telefone válido cadastrado: ' + ', '.join(n for n, _ in sem_telefone))
        desconhecidos = [n for n in telefones if n not in ctx.participantes]
        if desconhecidos:
            st.warning('Nomes em TELEFONES_WHATSAPP que não existem no bolão (confira a grafia): ' + ', '.join(desconhecidos))
    except (OSError, ValueError, KeyError, TypeError, RuntimeError):
        st.error('Não foi possível montar a mensagem. Confira os dados e tente novamente.')


def admin_lembretes_whatsapp():
    admin_lembretes_grupo_whatsapp()
    with st.expander('Envio automático pela API oficial da Meta (em testes, travado)'):
        _admin_whatsapp_api()
