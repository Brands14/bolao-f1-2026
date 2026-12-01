"""Lembretes de palpites por e-mail e WhatsApp: regras, montagem das mensagens e envio.

Este módulo não depende do Streamlit nem do app.py. Tudo o que ele precisa do restante do sistema
(leitura e gravação dos CSVs no GitHub, prazos das sessões, envio de e-mail, configuração) chega por
`ctx`, que o app liga com `vincular(globals())`. Uma rotina agendada (por exemplo, no GitHub Actions)
pode ligar o mesmo contrato às suas próprias funções e enviar os avisos sozinha, sem abrir o app.

As telas do painel do administrador ficam em lembretes_telas.py.
"""
import json
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from html import escape
from urllib.parse import quote

import pandas as pd
import pytz


# Contrato: nomes que o ambiente precisa fornecer ao vincular. A ligação falha na partida, com
# mensagem clara, se algum faltar (e não só no momento de enviar uma mensagem).
DEPENDENCIAS = (
    'AGENDA_F1_2026', 'ARQUIVO_DADOS', 'ARQUIVO_GABARITOS', 'BLOQUEAR_EMAILS_PALPITEIROS',
    'BLOQUEAR_WHATSAPP_PALPITEIROS', 'BREVO_API_KEY', 'EMAIL_ADMIN', 'URL_PLATAFORMA',
    'WHATSAPP_API_VERSAO', 'WHATSAPP_IDIOMA', 'WHATSAPP_MODELO', 'WHATSAPP_NUMERO_ADMIN',
    'WHATSAPP_PHONE_ID', 'WHATSAPP_TOKEN', '_alterar_livro_apuracao', '_endereco_email_simples',
    '_enviar_email_brevo', '_ler_dados_remotos', 'agora_brasilia', 'configuracao',
    'destinatario_email', 'emails_autorizados', 'estado_prazo_palpite', 'fuso_br',
    'gps_disponiveis_palpite', 'ler_dados', 'logger', 'participantes', 'sessoes_disponiveis',
)


class _Contexto:
    """Acesso, em tempo de uso, aos nomes fornecidos pelo ambiente (por exemplo, o app.py)."""

    def __init__(self):
        self.__dict__['_espaco'] = {}

    def vincular(self, espaco):
        faltam = [nome for nome in DEPENDENCIAS if nome not in espaco]
        if faltam:
            raise RuntimeError('Módulo de lembretes sem estas dependências: ' + ', '.join(faltam))
        self.__dict__['_espaco'] = espaco

    def __getattr__(self, nome):
        try:
            return self.__dict__['_espaco'][nome]
        except KeyError:
            raise AttributeError(f'O módulo de lembretes ainda não foi vinculado ou falta "{nome}".') from None


ctx = _Contexto()


def vincular(espaco):
    ctx.vincular(espaco)


ARQUIVO_EMAIL_LEMBRETES = 'envios_lembretes_2026.csv'
COLUNAS_EMAIL_LEMBRETES = ['Id','Usuario','GP','Tipo','Limite','Modo','Email','Estado','Atualizado_em']


ANTECEDENCIA_LEMBRETE = timedelta(minutes=30)


def preparar_lembretes(palpites,gabaritos,gp,tipo,agora=None):
    prazo = ctx.estado_prazo_palpite(gp,tipo,gabaritos,agora)
    if not prazo['aberto']:
        return prazo,[],[]
    enviados = set()
    if not palpites.empty:
        enviados = set(palpites.loc[(palpites['GP']==gp)&(palpites['Tipo']==tipo),'Usuario'].dropna())
    tarefas = []; sem_email = []
    for usuario in ctx.participantes:
        if usuario in enviados:
            continue
        email = ctx.emails_autorizados.get(usuario,'').strip()
        if not ctx._endereco_email_simples(email):
            sem_email.append(usuario)
            continue
        tarefas.append({'Usuario':usuario,'GP':gp,'Tipo':tipo,'Limite':prazo['limite'].isoformat(),
                        'Modo':'Teste' if ctx.BLOQUEAR_EMAILS_PALPITEIROS else 'Participantes',
                        'Email':ctx.destinatario_email(email)})
    return prazo,tarefas,sem_email


def montar_email_lembrete(tarefa,agora=None):
    limite = datetime.fromisoformat(tarefa['Limite']).astimezone(ctx.fuso_br)
    minutos = max(0,int((limite-ctx.agora_brasilia(agora)).total_seconds()//60))
    assunto = f"🏁 Palpites F1 — falta seu palpite para {tarefa['GP']} ({tarefa['Tipo']})"
    texto = (f"Olá, {tarefa['Usuario']}!\n\nAinda não encontramos seu palpite para o GP de "
             f"{tarefa['GP']} — {tarefa['Tipo']}.\n"
             f"Prazo final: {limite:%d/%m/%Y às %H:%M:%S} (Brasília). "
             f"Restam aproximadamente {minutos} minutos. Envie antes desse horário.\n\n"
             f"Acesse para palpitar: {ctx.URL_PLATAFORMA}\n\n"
             "Se você acabou de enviar, confira seu comprovante e desconsidere este lembrete.")
    if tarefa['Modo']=='Teste':
        assunto = '[TESTE ADMIN] '+assunto
        texto = 'Prévia de lembrete para '+tarefa['Usuario']+'. Enviado somente ao administrador.\n\n'+texto
    html = '<div style="font-family:Arial,sans-serif;line-height:1.6">'+''.join(
        '<p>'+escape(paragrafo).replace('\n','<br>')+'</p>' for paragrafo in texto.split('\n\n'))
    html += f'<p><a href="{escape(ctx.URL_PLATAFORMA,quote=True)}">Abrir Palpites F1</a></p></div>'
    return assunto,texto,html


def _livro_lembretes(transformar):
    return ctx._alterar_livro_apuracao(transformar,ARQUIVO_EMAIL_LEMBRETES,COLUNAS_EMAIL_LEMBRETES)


def enviar_lembretes(gp,tipo):
    from uuid import uuid4
    resumo = {'aceitos':0,'verificar':0,'cancelados':0,'ignorados':0,'sem_email':[],'erro':None}
    resultados = {}
    try:
        if not ctx.BREVO_API_KEY:
            raise ValueError('Configure a chave Brevo antes de enviar lembretes.')
        palpites,_ = ctx._ler_dados_remotos(ctx.ARQUIVO_DADOS)
        gabaritos,_ = ctx._ler_dados_remotos(ctx.ARQUIVO_GABARITOS)
        prazo,tarefas,sem_email = preparar_lembretes(palpites,gabaritos,gp,tipo)
        resumo['sem_email']=sem_email
        if not prazo['aberto']:
            raise ValueError(prazo['motivo'])
        if not ctx.BLOQUEAR_EMAILS_PALPITEIROS and ctx.agora_brasilia()<prazo['limite']-ANTECEDENCIA_LEMBRETE:
            raise ValueError('O envio aos participantes abre 30 minutos antes do fechamento.')
        def reservar(df):
            novas = []
            for tarefa in tarefas:
                anteriores = df.loc[(df['Usuario']==tarefa['Usuario'])&(df['GP']==gp)&
                    (df['Tipo']==tipo)&(df['Modo']==tarefa['Modo'])&
                    (df['Limite']==tarefa['Limite'])&~df['Estado'].isin(['Cancelado'])] if not df.empty else pd.DataFrame()
                if not anteriores.empty:
                    resumo['ignorados']+=1
                    continue
                novas.append(dict(tarefa,Id=uuid4().hex,Estado='Em envio',
                                  Atualizado_em=datetime.now(pytz.UTC).isoformat()))
            return (pd.concat([df,pd.DataFrame(novas)],ignore_index=True) if novas else None),novas
        reservadas = _livro_lembretes(reservar)
        for tarefa in reservadas:
            # Releitura imediatamente antes de cada mensagem para excluir quem
            # palpitou depois da prévia ou enquanto o lote estava em andamento.
            palpites,_ = ctx._ler_dados_remotos(ctx.ARQUIVO_DADOS)
            gabaritos,_ = ctx._ler_dados_remotos(ctx.ARQUIVO_GABARITOS)
            prazo,pendentes,_ = preparar_lembretes(palpites,gabaritos,gp,tipo)
            if not prazo['aberto'] or tarefa['Usuario'] not in {p['Usuario'] for p in pendentes}:
                resultados[tarefa['Id']]='Cancelado'
                resumo['cancelados']+=1
                continue
            # Uma falha/timeout após a tentativa fica pendente de conferência.
            # O lote reservado impede reenvio por outro clique ou administrador.
            resultados[tarefa['Id']]='Verificar'
            assunto,texto,html = montar_email_lembrete(tarefa)
            aceito = ctx._enviar_email_brevo(assunto,texto,html,tarefa['Email'],copia_admin=False)
            resultados[tarefa['Id']]='Aceito' if aceito else 'Verificar'
            resumo['aceitos' if aceito else 'verificar']+=1
    except (OSError,ValueError,KeyError,TypeError,RuntimeError) as erro:
        ctx.logger.warning('Lote de lembretes interrompido (%s).',type(erro).__name__)
        resumo['erro']='Não foi possível concluir o lote. Confira o controle de envios antes de continuar.'
        if isinstance(erro,ValueError):
            resumo['erro']=str(erro)
    finally:
        if resultados:
            def concluir(df):
                novo=df.copy()
                for identificador,estado in resultados.items():
                    novo.loc[novo['Id']==identificador,['Estado','Atualizado_em']]=[estado,datetime.now(pytz.UTC).isoformat()]
                return novo,None
            try:
                _livro_lembretes(concluir)
            except (OSError,ValueError,KeyError,TypeError,RuntimeError):
                resumo['erro']='Envios tentados, mas o controle final não foi atualizado. Confira os logs do Brevo. As reservas impedem duplicação.'
    return resumo


ARQUIVO_WHATSAPP_LEMBRETES = 'envios_whatsapp_2026.csv'
COLUNAS_WHATSAPP_LEMBRETES = ['Id','Usuario','GP','Tipo','Limite','Modo','Telefone_final','Estado','Atualizado_em']
ANTECEDENCIA_WHATSAPP = timedelta(minutes=15)
LIMITE_TESTE_WHATSAPP = 3   # em modo de teste todos os avisos vão ao mesmo número: poucos por envio
MODELO_WHATSAPP_TEXTO = ('Olá, {{1}}! 🏁 Ainda não encontramos seu palpite para {{2}} no Bolão F1. '
                         'O prazo termina em {{3}} (Brasília). Palpite aqui: {{4}} Boa sorte!')


def _telefones_whatsapp():
    """{participante: telefone} vindo de TELEFONES_WHATSAPP (JSON); os números não ficam no código."""
    bruto = ctx.configuracao('TELEFONES_WHATSAPP')
    if not bruto:
        return {}
    try:
        dados = json.loads(bruto) if isinstance(bruto, str) else dict(bruto)
    except (ValueError, TypeError):
        ctx.logger.warning('TELEFONES_WHATSAPP inválido; nenhum telefone carregado.')
        return {}
    return {str(k): str(v) for k, v in dados.items()} if isinstance(dados, dict) else {}


def normalizar_telefone_whatsapp(valor):
    """Só dígitos, com DDI. Sem DDI (10 ou 11 dígitos) assume Brasil (55). Inválido → None."""
    digitos = ''.join(c for c in str(valor or '') if c.isdigit())
    if len(digitos) in (10, 11):
        digitos = '55' + digitos
    return digitos if 12 <= len(digitos) <= 15 else None


def destinatario_whatsapp(telefone):
    return normalizar_telefone_whatsapp(ctx.WHATSAPP_NUMERO_ADMIN) if ctx.BLOQUEAR_WHATSAPP_PALPITEIROS else telefone


def _texto_parametro_whatsapp(valor):
    # A Meta rejeita quebras de linha, tabulações e parâmetros vazios.
    return (' '.join(str(valor).split())[:500]) or '-'


def _detalhe_erro_whatsapp(erro):
    try:
        info = json.loads(erro.read().decode()).get('error', {})
        return f"HTTP {erro.code} · código {info.get('code')} · {str(info.get('message', ''))[:140]}"
    except (ValueError, AttributeError, OSError):
        return f'HTTP {erro.code}'


def _enviar_whatsapp_modelo(telefone, parametros):
    """Envia o modelo aprovado. Retorna (estado, detalhe): Aceito | Recusado | Verificar.

    Recusado = a Meta respondeu erro 4xx (nada foi enviado; pode tentar de novo).
    Verificar = resposta incerta (tempo esgotado, 5xx, resposta sem id); não reenviar sem conferir.
    """
    numero = normalizar_telefone_whatsapp(telefone)
    if not (ctx.WHATSAPP_TOKEN and ctx.WHATSAPP_PHONE_ID and numero):
        return 'Recusado', 'Configuração ou número de destino ausente.'
    modelo = {'name': ctx.WHATSAPP_MODELO, 'language': {'code': ctx.WHATSAPP_IDIOMA}}
    if ctx.WHATSAPP_MODELO != 'hello_world':   # modelo de exemplo da Meta não tem variáveis
        modelo['components'] = [{'type': 'body', 'parameters': [
            {'type': 'text', 'text': _texto_parametro_whatsapp(p)} for p in parametros]}]
    carga = {'messaging_product': 'whatsapp', 'recipient_type': 'individual',
             'to': '+' + numero, 'type': 'template', 'template': modelo}   # com '+', como a Meta recomenda
    req = urllib.request.Request(
        f'https://graph.facebook.com/{ctx.WHATSAPP_API_VERSAO}/{ctx.WHATSAPP_PHONE_ID}/messages',
        data=json.dumps(carga).encode(), method='POST',
        headers={'Authorization': f'Bearer {ctx.WHATSAPP_TOKEN}', 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=15) as resposta:
            corpo = json.loads(resposta.read().decode())
    except urllib.error.HTTPError as erro:
        detalhe = _detalhe_erro_whatsapp(erro)
        ctx.logger.warning('WhatsApp: envio recusado (%s).', erro.code)
        return ('Recusado' if 400 <= erro.code < 500 else 'Verificar'), detalhe
    except (OSError, ValueError):
        ctx.logger.warning('WhatsApp: resposta incerta ao enviar.')
        return 'Verificar', 'Sem resposta confiável da Meta (tempo esgotado ou resposta inválida).'
    if isinstance(corpo, dict) and corpo.get('messages'):
        return 'Aceito', ''
    return 'Verificar', 'A Meta respondeu sem identificar a mensagem.'


def montar_parametros_lembrete_whatsapp(tarefa):
    limite = datetime.fromisoformat(tarefa['Limite']).astimezone(ctx.fuso_br)
    nome = f"[TESTE] {tarefa['Usuario']}" if tarefa['Modo'] == 'Teste' else tarefa['Usuario']
    return [nome, f"{tarefa['GP']} ({tarefa['Tipo']})", f'{limite:%d/%m às %H:%M}', ctx.URL_PLATAFORMA]


def testar_conexao_whatsapp():
    destino = normalizar_telefone_whatsapp(ctx.WHATSAPP_NUMERO_ADMIN)
    if not destino:
        return 'Recusado', 'Defina WHATSAPP_NUMERO_ADMIN.'
    return _enviar_whatsapp_modelo(destino, ['[TESTE] Administrador', 'GP de teste (conexão)', 'agora', ctx.URL_PLATAFORMA])


def preparar_lembretes_whatsapp(palpites, gabaritos, gp, tipo, agora=None):
    prazo = ctx.estado_prazo_palpite(gp, tipo, gabaritos, agora)
    if not prazo['aberto']:
        return prazo, [], []
    enviados = set()
    if not palpites.empty:
        enviados = set(palpites.loc[(palpites['GP'] == gp) & (palpites['Tipo'] == tipo), 'Usuario'].dropna())
    telefones = _telefones_whatsapp()
    tarefas, sem_telefone = [], []
    for usuario in ctx.participantes:
        if usuario in enviados:
            continue
        destino = destinatario_whatsapp(normalizar_telefone_whatsapp(telefones.get(usuario)))
        if not destino:
            sem_telefone.append(usuario)
            continue
        tarefas.append({'Usuario': usuario, 'GP': gp, 'Tipo': tipo, 'Limite': prazo['limite'].isoformat(),
                        'Modo': 'Teste' if ctx.BLOQUEAR_WHATSAPP_PALPITEIROS else 'Participantes',
                        'Telefone': destino})
    return prazo, tarefas, sem_telefone


def _livro_whatsapp(transformar):
    return ctx._alterar_livro_apuracao(transformar, ARQUIVO_WHATSAPP_LEMBRETES, COLUNAS_WHATSAPP_LEMBRETES)


def enviar_lembretes_whatsapp(gp, tipo):
    from uuid import uuid4
    resumo = {'aceitos': 0, 'recusados': 0, 'verificar': 0, 'cancelados': 0, 'ignorados': 0,
              'limitados': 0, 'detalhes': [], 'erro': None}
    resultados = {}
    try:
        if not (ctx.WHATSAPP_TOKEN and ctx.WHATSAPP_PHONE_ID):
            raise ValueError('Configure WHATSAPP_TOKEN e WHATSAPP_PHONE_ID antes de enviar lembretes.')
        palpites, _ = ctx._ler_dados_remotos(ctx.ARQUIVO_DADOS)
        gabaritos, _ = ctx._ler_dados_remotos(ctx.ARQUIVO_GABARITOS)
        prazo, tarefas, _ = preparar_lembretes_whatsapp(palpites, gabaritos, gp, tipo)
        if not prazo['aberto']:
            raise ValueError(prazo['motivo'])
        if not ctx.BLOQUEAR_WHATSAPP_PALPITEIROS and ctx.agora_brasilia() < prazo['limite'] - ANTECEDENCIA_WHATSAPP:
            raise ValueError('O envio aos participantes abre 15 minutos antes do fechamento.')
        if ctx.BLOQUEAR_WHATSAPP_PALPITEIROS and len(tarefas) > LIMITE_TESTE_WHATSAPP:
            resumo['limitados'] = len(tarefas) - LIMITE_TESTE_WHATSAPP
            tarefas = tarefas[:LIMITE_TESTE_WHATSAPP]

        def reservar(df):
            novas = []
            for tarefa in tarefas:
                anteriores = df.loc[(df['Usuario'] == tarefa['Usuario']) & (df['GP'] == gp) &
                                    (df['Tipo'] == tipo) & (df['Modo'] == tarefa['Modo']) &
                                    (df['Limite'] == tarefa['Limite']) &
                                    ~df['Estado'].isin(['Cancelado', 'Recusado'])] if not df.empty else pd.DataFrame()
                if not anteriores.empty:
                    resumo['ignorados'] += 1
                    continue
                novas.append({'Id': uuid4().hex, 'Usuario': tarefa['Usuario'], 'GP': gp, 'Tipo': tipo,
                              'Limite': tarefa['Limite'], 'Modo': tarefa['Modo'],
                              'Telefone_final': tarefa['Telefone'][-4:], 'Estado': 'Em envio',
                              'Atualizado_em': datetime.now(pytz.UTC).isoformat()})
            return (pd.concat([df, pd.DataFrame(novas)], ignore_index=True) if novas else None), novas
        reservadas = _livro_whatsapp(reservar)
        for linha in reservadas:
            # Releitura antes de cada mensagem: quem palpitou no meio do lote é excluído.
            palpites, _ = ctx._ler_dados_remotos(ctx.ARQUIVO_DADOS)
            gabaritos, _ = ctx._ler_dados_remotos(ctx.ARQUIVO_GABARITOS)
            prazo, pendentes, _ = preparar_lembretes_whatsapp(palpites, gabaritos, gp, tipo)
            tarefa = next((p for p in pendentes if p['Usuario'] == linha['Usuario']), None)
            if not prazo['aberto'] or tarefa is None:
                resultados[linha['Id']] = 'Cancelado'
                resumo['cancelados'] += 1
                continue
            resultados[linha['Id']] = 'Verificar'   # falha/timeout após a tentativa fica para conferência
            estado, detalhe = _enviar_whatsapp_modelo(tarefa['Telefone'], montar_parametros_lembrete_whatsapp(tarefa))
            resultados[linha['Id']] = estado
            resumo[{'Aceito': 'aceitos', 'Recusado': 'recusados'}.get(estado, 'verificar')] += 1
            if detalhe:
                resumo['detalhes'].append(f"{linha['Usuario']}: {detalhe}")
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as erro:
        ctx.logger.warning('Lote de lembretes WhatsApp interrompido (%s).', type(erro).__name__)
        resumo['erro'] = str(erro) if isinstance(erro, ValueError) else \
            'Não foi possível concluir o lote. Confira o controle de envios antes de continuar.'
    finally:
        if resultados:
            def concluir(df):
                novo = df.copy()
                for identificador, estado in resultados.items():
                    novo.loc[novo['Id'] == identificador, ['Estado', 'Atualizado_em']] = [estado, datetime.now(pytz.UTC).isoformat()]
                return novo, None
            try:
                _livro_whatsapp(concluir)
            except (OSError, ValueError, KeyError, TypeError, RuntimeError):
                resumo['erro'] = 'Envios tentados, mas o controle final não foi atualizado. As reservas impedem duplicação.'
    return resumo


DIAS_SEMANA_PT = ('segunda', 'terça', 'quarta', 'quinta', 'sexta', 'sábado', 'domingo')


def palpiteiros_pendentes(palpites, gp, tipo):
    """Participantes sem palpite na sessão (palpite em outra sessão não conta)."""
    enviados = set()
    if not palpites.empty and {'Usuario', 'GP', 'Tipo'}.issubset(palpites.columns):
        enviados = set(palpites.loc[(palpites['GP'] == gp) & (palpites['Tipo'] == tipo), 'Usuario'].dropna())
    return [p for p in ctx.participantes if p not in enviados]


def montar_mensagem_grupo_whatsapp(gp, tipo, limite, pendentes, agora=None):
    """Texto pronto para colar no grupo (formatação do WhatsApp: *negrito*). None se ninguém falta."""
    if not pendentes:
        return None
    limite = limite.astimezone(ctx.fuso_br)
    urgente = limite - ctx.agora_brasilia(agora) <= timedelta(minutes=30)
    titulo = next((e['Titulo'] for e in ctx.AGENDA_F1_2026 if e['GP'] == gp), gp)
    linhas = ['⚠️ *ÚLTIMOS MINUTOS!*' if urgente else '🏁 *Bolão F1*',
              f'*{titulo} · {tipo}*',
              f'⏰ Palpites fecham {DIAS_SEMANA_PT[limite.weekday()]} ({limite:%d/%m}) às {limite:%H:%M} (Brasília).',
              '', 'Ainda não palpitaram:']
    linhas += [f'• {nome}' for nome in pendentes]
    linhas += ['', f'👉 {ctx.URL_PLATAFORMA}']
    return '\n'.join(linhas)


def link_whatsapp_texto(texto):
    """Abre o WhatsApp (app ou web) com o texto pronto; a pessoa escolhe o grupo e envia."""
    return 'https://wa.me/?text=' + quote(texto, safe='')


def mensagem_individual_whatsapp(nome, gp, tipo, limite, agora=None):
    """Aviso pessoal para quem ainda não palpitou (um por conversa)."""
    limite = limite.astimezone(ctx.fuso_br)
    urgente = limite - ctx.agora_brasilia(agora) <= timedelta(minutes=30)
    titulo = next((e['Titulo'] for e in ctx.AGENDA_F1_2026 if e['GP'] == gp), gp)
    primeiro = str(nome).split()[0] if str(nome).split() else str(nome)
    abertura = f'⚠️ {primeiro}, últimos minutos!' if urgente else f'Olá, {primeiro}! 🏁'
    return (f'{abertura} Você ainda não palpitou no Bolão F1 para *{titulo} · {tipo}*. '
            f'O prazo termina {DIAS_SEMANA_PT[limite.weekday()]} ({limite:%d/%m}) às {limite:%H:%M} (Brasília). '
            f'Palpite aqui: {ctx.URL_PLATAFORMA}')


def link_whatsapp_contato(telefone, texto):
    """Abre a conversa direta com a pessoa, com o texto pronto. None se o telefone for inválido."""
    numero = normalizar_telefone_whatsapp(telefone)
    return f'https://wa.me/{numero}?text=' + quote(texto, safe='') if numero else None
