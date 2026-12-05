"""Testes locais, sem acesso ao GitHub ou envio real de e-mails.
Execute: python -m unittest discover -s entrega -v
"""
import ast
import importlib.util
import io
import json
import os
from pathlib import Path
import random
import sys
import tempfile
import unittest
from datetime import timedelta
import numpy as np
from unittest.mock import patch, MagicMock
from urllib.error import HTTPError

import pandas as pd
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parent
os.environ.setdefault('GITHUB_TOKEN','token-apenas-para-testes')
sys.path.insert(0,str(ROOT))
import app
import f1_dados
import f1_fontes
import f1_telas
import lembretes
import lembretes_telas
import gabarito_openf1
import resultados_grupo
import simulador


def setUpModule():
    global _rede_bloqueada
    _rede_bloqueada=patch.object(app.urllib.request,'urlopen',side_effect=app.urllib.error.URLError('Rede desativada nos testes'))
    _rede_bloqueada.start()


def tearDownModule():
    _rede_bloqueada.stop()


REFERENCIA_ORIGINAL = 'def check_ponto(palpite, gabarito, chave, valor_pontos):\n    val_p = str(palpite.get(chave, \'\')).strip()\n    val_g = str(gabarito.get(chave, \'\')).strip()\n    return valor_pontos if (val_p and val_p == val_g) else 0\n\ndef calcular_pontos_sessao(palpite, gabarito):\n    pontos = 0\n    tipo = palpite.get(\'Tipo\', \'\')\n    \n    if "Classificação" in tipo or "Qualy Sprint" in tipo:\n        pontos += check_ponto(palpite, gabarito, \'Pole\', 100)\n    elif tipo == "Corrida Principal":\n        pontos += check_ponto(palpite, gabarito, \'P1\', 150)\n        pontos += check_ponto(palpite, gabarito, \'P2\', 125)\n        pontos += check_ponto(palpite, gabarito, \'P3\', 100)\n        pontos += check_ponto(palpite, gabarito, \'P4\', 85)\n        pontos += check_ponto(palpite, gabarito, \'P5\', 70)\n        pontos += check_ponto(palpite, gabarito, \'P6\', 60)\n        pontos += check_ponto(palpite, gabarito, \'P7\', 50)\n        pontos += check_ponto(palpite, gabarito, \'P8\', 40)\n        pontos += check_ponto(palpite, gabarito, \'P9\', 25)\n        pontos += check_ponto(palpite, gabarito, \'P10\', 15)\n        pontos += check_ponto(palpite, gabarito, \'VoltaRapida\', 75)\n        pontos += check_ponto(palpite, gabarito, \'PrimeiroAbandono\', 200)\n        pontos += check_ponto(palpite, gabarito, \'MaisUltrapassagens\', 75)\n        \n        top10_p = [str(palpite.get(f\'P{i}\', \'\')).strip() for i in range(1, 11)]\n        top10_g = [str(gabarito.get(f\'P{i}\', \'\')).strip() for i in range(1, 11)]\n        if all(top10_p) and all(top10_g):\n            if top10_p == top10_g: pontos += 600\n            elif top10_p[:5] == top10_g[:5]: pontos += 450\n            elif top10_p[:3] == top10_g[:3]: pontos += 300\n    elif tipo == "Corrida Sprint":\n        pontos += check_ponto(palpite, gabarito, \'P1\', 80)\n        pontos += check_ponto(palpite, gabarito, \'P2\', 70)\n        pontos += check_ponto(palpite, gabarito, \'P3\', 60)\n        pontos += check_ponto(palpite, gabarito, \'P4\', 50)\n        pontos += check_ponto(palpite, gabarito, \'P5\', 40)\n        pontos += check_ponto(palpite, gabarito, \'P6\', 30)\n        pontos += check_ponto(palpite, gabarito, \'P7\', 20)\n        pontos += check_ponto(palpite, gabarito, \'P8\', 10)\n        \n    return pontos'


class CompatibilidadeTest(unittest.TestCase):
    def test_dez_mil_comparacoes_com_original(self):
        namespace = {}
        exec(REFERENCIA_ORIGINAL, namespace)
        rng = random.Random(2026)
        valores = ['', 'Max Verstappen', 'George Russell', ' A ', 'A', float('nan'), None, 0]
        for _ in range(10000):
            palpite = {c:rng.choice(valores) for c in app.CAMPOS_PALPITE if rng.random() > .1}
            gabarito = {c:rng.choice(valores) for c in app.CAMPOS_PALPITE if rng.random() > .1}
            palpite['Tipo'] = rng.choice(app.SESSOES + ['outro', 'Classificação teste'])
            self.assertEqual(app.calcular_pontos_sessao(palpite,gabarito),
                             namespace['calcular_pontos_sessao'](palpite,gabarito))

    def test_assinaturas_originais(self):
        import inspect
        assinaturas = {
            'ler_dados': '(arquivo)',
            'registrar_historico': '(usuario, gp, tipo, acao)',
            'guardar_dados': '(novos_dados, nome_arquivo, eh_edicao_admin=False)',
            'deletar_registro_github': '(arquivo, mascara_filtro)',
            'enviar_recibo_email': '(dados, email_destino)',
            'check_ponto': '(palpite, gabarito, chave, valor_pontos)',
            'calcular_pontos_sessao': '(palpite, gabarito)',
            'exibir_foto_piloto': '(nome)', 'index_piloto': '(val)'}
        for nome,assinatura in assinaturas.items():
            self.assertEqual(str(inspect.signature(getattr(app,nome))),assinatura)

class PontuacaoTest(unittest.TestCase):
    def test_totais(self):
        dados = dict.fromkeys(app.CAMPOS_PALPITE,'Piloto')
        dados['Tipo'] = 'Corrida Principal'
        self.assertEqual(app.calcular_pontos_sessao(dados,dados),1670)
        dados['Tipo'] = 'Corrida Sprint'
        self.assertEqual(app.calcular_pontos_sessao(dados,dados),360)
        for tipo in app.SESSOES:
            if 'Pole' in tipo:
                dados['Tipo'] = tipo
                self.assertEqual(app.calcular_pontos_sessao(dados,dados),100)

    def test_bonus_exclusivo_e_preenchimento(self):
        real = {f'P{i}':str(i) for i in range(1,11)}
        for n,bonus in [(3,300),(5,450),(10,600)]:
            palpite = {**{f'P{i}':'outro' for i in range(1,11)},
                       **{f'P{i}':str(i) for i in range(1,n+1)},'Tipo':'Corrida Principal'}
            esperado = sum(list(app.PONTOS_PRINCIPAL.values())[:n])+bonus
            self.assertEqual(app.calcular_pontos_sessao(palpite,real),esperado)
        palpite['P10']=''
        self.assertEqual(app._bonus_principal(palpite,real),0)

    def test_ultimo_gabarito_palpite_e_equipes(self):
        p = pd.DataFrame([{'Usuario':'Rodolfo Brandão','GP':'Brasil','Tipo':'Corrida Sprint','P1':'A'},
                          {'Usuario':'Rodolfo Brandão','GP':'Brasil','Tipo':'Corrida Sprint','P1':'B'},
                          {'Usuario':'Outro','GP':'México','Tipo':'Corrida Sprint','P1':'A'}])
        g = pd.DataFrame([{'GP':'Brasil','Tipo':'Corrida Sprint','P1':'A'},
                          {'GP':'Brasil','Tipo':'Corrida Sprint','P1':'B'}])
        resultado = app.processar_resultados(p,g)
        self.assertEqual(len(resultado),1)
        # NaN pode pontuar no original; neste exemplo os campos inexistentes são ''.
        self.assertEqual(resultado.iloc[0]['Pontos'],80)
        self.assertEqual(resultado.iloc[0]['Equipe'],app.EQUIPE_POR_USUARIO['Rodolfo Brandão'])


class PersistenciaTest(unittest.TestCase):
    def setUp(self):
        app._ler_dados_cache.clear()

    def test_upsert_preserva_outros_e_log_apos_gravar(self):
        atual = pd.DataFrame([{'Usuario':'A','GP':'Brasil','Tipo':'Corrida Sprint','P1':'X'},
                              {'Usuario':'B','GP':'Brasil','Tipo':'Corrida Sprint','P1':'Y'}])
        novo = {'Usuario':'A','GP':'Brasil','Tipo':'Corrida Sprint','P1':'Z'}
        with patch.object(app,'_ler_dados_remotos',return_value=(atual,'sha')), \
             patch.object(app,'_escrever_csv',return_value=True) as escrita, \
             patch.object(app,'registrar_historico') as log:
            self.assertTrue(app.guardar_dados(novo,'teste'))
            salvo=escrita.call_args.args[1]
            self.assertEqual(salvo['P1'].tolist(),['Y','Z'])
            log.assert_called_once_with('A','Brasil','Corrida Sprint','alterou')

    def test_falha_na_escrita_nao_gera_log(self):
        with patch.object(app,'_ler_dados_remotos',return_value=(pd.DataFrame(),None)), \
             patch.object(app,'_escrever_csv',return_value=False),patch.object(app,'registrar_historico') as log:
            self.assertFalse(app.guardar_dados({'GP':'Brasil','Tipo':'x','Usuario':'A'},'teste'))
            log.assert_not_called()

    def test_conflito_rele_e_preserva_novo_registro(self):
        df1=pd.DataFrame([{'v':1}]);df2=pd.DataFrame([{'v':1},{'v':2}])
        erro=HTTPError('https://example.test',409,'conflito',None,None)
        with patch.object(app,'_ler_dados_remotos',side_effect=[(df1,'s1'),(df2,'s2')]), \
             patch.object(app,'_escrever_csv',side_effect=[erro,True]) as escrita:
            def adicionar(df):
                return pd.concat([df,pd.DataFrame([{'v':3}])],ignore_index=True),None
            ok,_=app._atualizar_csv('teste',adicionar,'msg')
            self.assertTrue(ok)
            self.assertEqual(escrita.call_args.args[1]['v'].tolist(),[1,2,3])

    def test_leitura_cache(self):
        with patch.object(app,'_ler_dados_remotos',return_value=(pd.DataFrame([{'v':1}]),'s')) as ler:
            pagina = AppTest.from_string("import app\napp.ler_dados('cache')\napp.ler_dados('cache')\n")
            pagina.run()
            self.assertEqual(len(pagina.exception),0)
            self.assertEqual(ler.call_count,1)

    def test_exclusao_rejeita_snapshot_obsoleto(self):
        df=pd.DataFrame([{'v':1}])
        with patch.object(app,'ler_dados',return_value=(df,'antigo')), \
             patch.object(app,'_ler_dados_remotos',return_value=(df,'novo')),patch.object(app,'_escrever_csv') as escrita:
            self.assertFalse(app.deletar_registro_github('teste',pd.Series([False])))
            escrita.assert_not_called()

    def test_404_diferente_de_403(self):
        for codigo in (404,403):
            erro=HTTPError('https://example.test',codigo,'erro',None,None)
            with patch.object(app.urllib.request,'urlopen',side_effect=erro):
                if codigo==404:
                    df,sha=app._ler_dados_remotos('teste')
                    self.assertTrue(df.empty);self.assertIsNone(sha)
                else:
                    with self.assertRaises(HTTPError):app._ler_dados_remotos('teste')

    def test_recibo_sprint_smtp_simulado(self):
        dados = app._dados_palpite('Rodolfo Brandão','Brasil','Corrida Sprint',dict.fromkeys(app.CAMPOS_PALPITE,'Piloto'))
        with patch.object(app,'BREVO_API_KEY',None),patch.object(app.smtplib,'SMTP') as smtp:
            self.assertTrue(app.enviar_recibo_email(dados,'destino@example.test'))
            mensagem=smtp.return_value.__enter__.return_value.send_message.call_args.args[0]
            texto=mensagem.get_payload()[0].get_payload(decode=True).decode()
            self.assertIn('8º colocado: Piloto',texto)
            self.assertNotIn('9º colocado:',texto)


class EmailBrevoTest(unittest.TestCase):
    def setUp(self):
        self.config=patch.multiple(app,BREVO_API_KEY='chave-ficticia-teste',EMAIL_REMETENTE='remetente@example.test',NOME_REMETENTE='Palpiteiros F1',BLOQUEAR_EMAILS_PALPITEIROS=False)
        self.config.start()
        self.dados=app._dados_palpite('Participante <teste>','Brasil','Corrida Principal',dict.fromkeys(app.CAMPOS_PALPITE,'Piloto & equipe'))

    def tearDown(self):
        self.config.stop()

    def resposta(self,conteudo=None,status=201):
        resposta=MagicMock();resposta.status=status
        resposta.read.return_value=json.dumps({'messageId':'<teste@brevo>'} if conteudo is None else conteudo).encode()
        retorno=MagicMock();retorno.__enter__.return_value=resposta
        return retorno

    def test_brevo_usa_https_sem_smtp_e_sem_token_github(self):
        with patch.object(app.urllib.request,'urlopen',return_value=self.resposta()) as abrir,patch.object(app.smtplib,'SMTP') as smtp:
            self.assertTrue(app.enviar_recibo_email(self.dados,'destino@example.test'))
        req=abrir.call_args.args[0];payload=json.loads(req.data)
        self.assertEqual(req.full_url,'https://api.brevo.com/v3/smtp/email');self.assertEqual(req.method,'POST')
        headers={k.lower():v for k,v in req.headers.items()}
        self.assertEqual(headers['api-key'],'chave-ficticia-teste');self.assertNotIn('authorization',headers)
        self.assertEqual(payload['sender']['email'],'remetente@example.test')
        self.assertEqual(payload['to'],[{'email':'destino@example.test'}]);self.assertEqual(payload['bcc'],[{'email':app.EMAIL_ADMIN}])
        self.assertIn('10º colocado: Piloto & equipe',payload['textContent'])
        self.assertIn('Participante &lt;teste&gt;',payload['htmlContent']);self.assertNotIn('<teste>',payload['htmlContent'])
        smtp.assert_not_called();abrir.assert_called_once()

    def test_recibo_do_administrador_nao_duplica_destinatario(self):
        with patch.object(app.urllib.request,'urlopen',return_value=self.resposta()) as abrir:
            self.assertTrue(app.enviar_recibo_email(self.dados,app.EMAIL_ADMIN.upper()))
        self.assertNotIn('bcc',json.loads(abrir.call_args.args[0].data))

    def test_teste_envia_so_ao_bolao_sem_gravar_palpite(self):
        with patch.object(app.urllib.request,'urlopen',return_value=self.resposta()) as abrir,patch.object(app,'guardar_dados') as salvar:
            self.assertTrue(app.enviar_email_teste())
        payload=json.loads(abrir.call_args.args[0].data)
        self.assertEqual(payload['to'],[{'email':app.EMAIL_ADMIN}]);self.assertNotIn('bcc',payload)
        self.assertIn('Nenhum palpite foi criado ou alterado',payload['textContent']);salvar.assert_not_called()

    def test_sem_chave_nao_faz_requisicao_de_teste(self):
        with patch.object(app,'BREVO_API_KEY',None),patch.object(app.urllib.request,'urlopen') as abrir:
            self.assertFalse(app.enviar_email_teste());abrir.assert_not_called()

    def test_endereco_invalido_nao_faz_requisicao(self):
        for endereco in ('','a@teste','a@teste.com\nBcc: outro@teste.com','a@teste.com,outra@teste.com'):
            with self.subTest(endereco=endereco),patch.object(app.urllib.request,'urlopen') as abrir:
                self.assertFalse(app.enviar_recibo_email(self.dados,endereco));abrir.assert_not_called()

    def test_api_recusada_nao_tenta_smtp_nem_repete(self):
        for codigo in (400,401,403,429,500):
            with self.subTest(codigo=codigo),patch.object(app.urllib.request,'urlopen',side_effect=HTTPError('https://api.brevo.com',codigo,'erro',None,None)) as abrir,patch.object(app.smtplib,'SMTP') as smtp:
                self.assertFalse(app.enviar_recibo_email(self.dados,'destino@example.test'));abrir.assert_called_once();smtp.assert_not_called()

    def test_timeout_nao_repete_para_evitar_duplicidade(self):
        with patch.object(app.urllib.request,'urlopen',side_effect=TimeoutError()) as abrir,patch.object(app.smtplib,'SMTP') as smtp:
            self.assertFalse(app.enviar_recibo_email(self.dados,'destino@example.test'));abrir.assert_called_once();smtp.assert_not_called()

    def test_exige_confirmacao_da_api(self):
        for conteudo,status in (({},201),({'messageId':''},201),({'messageId':'id'},200),([],201)):
            with self.subTest(conteudo=conteudo,status=status),patch.object(app.urllib.request,'urlopen',return_value=self.resposta(conteudo,status)):
                self.assertFalse(app.enviar_recibo_email(self.dados,'destino@example.test'))

    def test_corpos_preservam_campos_de_pole_sprint_e_principal(self):
        for tipo,esperado,ausente in [('Classificação Principal (Pole)','Pole position','1º colocado'),('Corrida Sprint','8º colocado','9º colocado'),('Corrida Principal','10º colocado',None)]:
            with self.subTest(tipo=tipo):
                dados=dict(self.dados,Tipo=tipo);texto,html=app.montar_recibo_email(dados)
                self.assertIn(esperado,texto);self.assertIn(esperado,html)
                if ausente:self.assertNotIn(ausente,texto)
                self.assertIn(dados['Data_Envio'],texto);self.assertIn('Piloto &amp; equipe',html)

    def test_mantem_smtp_legado_sem_chave_brevo(self):
        with patch.object(app,'BREVO_API_KEY',None),patch.object(app,'_enviar_recibo_smtp',return_value=True) as smtp,patch.object(app.urllib.request,'urlopen') as abrir:
            self.assertTrue(app.enviar_recibo_email(self.dados,'destino@example.test'));smtp.assert_called_once_with(self.dados,'destino@example.test');abrir.assert_not_called()


class BloqueioEmailTest(unittest.TestCase):
    def setUp(self):
        self.config=patch.multiple(app,BLOQUEAR_EMAILS_PALPITEIROS=True,BREVO_API_KEY='chave-ficticia',EMAIL_REMETENTE='remetente@example.test')
        self.config.start();self.addCleanup(self.config.stop)
        self.dados=app._dados_palpite('Rodolfo Brandão','Brasil','Corrida Principal',dict.fromkeys(app.CAMPOS_PALPITE,'Piloto'))

    def resposta(self):
        r=MagicMock();r.__enter__.return_value.status=201
        r.__enter__.return_value.read.return_value=b'{"messageId":"teste"}'
        return r

    def test_recibos_brevo_entregues_apenas_ao_admin(self):
        for destino in ('palpiteiro@example.test',app.EMAIL_ADMIN,app.EMAIL_ADMIN.upper()):
            with self.subTest(destino=destino),patch.object(app.urllib.request,'urlopen',return_value=self.resposta()) as rede:
                self.assertTrue(app.enviar_recibo_email(self.dados,destino))
                payload=json.loads(rede.call_args.args[0].data)
                self.assertEqual(payload['to'],[{'email':app.EMAIL_ADMIN}])
                self.assertNotIn('bcc',payload);self.assertNotIn('cc',payload)
                self.assertIn('Rodolfo Brandão',payload['textContent'])

    def test_transporte_direto_sem_copia_tambem_nao_contorna_bloqueio(self):
        with patch.object(app.urllib.request,'urlopen',return_value=self.resposta()) as rede:
            self.assertTrue(app._enviar_email_brevo('Assunto','Texto','<p>Texto</p>','outro@example.test',copia_admin=False))
            self.assertEqual(json.loads(rede.call_args.args[0].data)['to'],[{'email':app.EMAIL_ADMIN}])

    def test_fallback_smtp_so_tem_admin_no_envelope(self):
        from email.utils import getaddresses
        with patch.object(app,'BREVO_API_KEY',None),patch.object(app.smtplib,'SMTP') as smtp:
            self.assertTrue(app.enviar_recibo_email(self.dados,'palpiteiro@example.test'))
            msg=smtp.return_value.__enter__.return_value.send_message.call_args.args[0]
            enderecos=[e for _,e in getaddresses([msg[h] for h in ('To','Cc','Bcc') if msg.get(h)])]
            self.assertEqual(enderecos,[app.EMAIL_ADMIN])

    def test_liberacao_explicita_restaura_palpiteiro_e_copia_admin(self):
        with patch.object(app,'BLOQUEAR_EMAILS_PALPITEIROS',False),patch.object(app.urllib.request,'urlopen',return_value=self.resposta()) as rede:
            self.assertTrue(app.enviar_recibo_email(self.dados,'palpiteiro@example.test'))
            payload=json.loads(rede.call_args.args[0].data)
            self.assertEqual(payload['to'],[{'email':'palpiteiro@example.test'}])
            self.assertEqual(payload['bcc'],[{'email':app.EMAIL_ADMIN}])
        with patch.object(app,'BLOQUEAR_EMAILS_PALPITEIROS',False),patch.object(app,'BREVO_API_KEY',None),patch.object(app.smtplib,'SMTP') as smtp:
            self.assertTrue(app.enviar_recibo_email(self.dados,'palpiteiro@example.test'))
            msg=smtp.return_value.__enter__.return_value.send_message.call_args.args[0]
            self.assertIn('palpiteiro@example.test',msg['To']);self.assertIn(app.EMAIL_ADMIN,msg['To'])

    def test_falha_brevo_nao_tenta_participante_nem_smtp(self):
        with patch.object(app.urllib.request,'urlopen',side_effect=TimeoutError()) as rede,patch.object(app.smtplib,'SMTP') as smtp:
            self.assertFalse(app.enviar_recibo_email(self.dados,'palpiteiro@example.test'))
            rede.assert_called_once();smtp.assert_not_called()
            self.assertEqual(json.loads(rede.call_args.args[0].data)['to'],[{'email':app.EMAIL_ADMIN}])


class InterfaceTest(unittest.TestCase):
    def setUp(self):
        # A página usa dados sintéticos exclusivamente neste processo de testes.
        self.temp=tempfile.TemporaryDirectory()
        arquivo=Path(self.temp.name)/'pagina.py'
        arquivo.write_text('import app\napp.main()\n')
        self.palpites=pd.DataFrame([app._dados_palpite('Rodolfo Brandão','Brasil','Corrida Principal',
            {**dict.fromkeys(app.CAMPOS_PALPITE,''),'P1':'Max Verstappen'})])
        self.gabaritos=pd.DataFrame([{'GP':'México','Tipo':'Classificação Principal (Pole)','Pole':'Max Verstappen'}])
        def ler(nome):
            if nome==app.ARQUIVO_DADOS:return self.palpites.copy(),'sha'
            if nome==app.ARQUIVO_GABARITOS:return self.gabaritos.copy(),'sha'
            return pd.DataFrame(),None
        self.mock=patch.object(app,'ler_dados',side_effect=ler)
        self.mock.start()
        # Data fixa (uma semana antes do GP do Brasil): sem isso o teste depende do dia em que roda
        # e quebra quando o GP já passou. Quem passa uma data explícita continua recebendo a própria.
        hoje=app.fuso_br.localize(app.datetime(2026,11,1,12));original=app.agora_brasilia
        self.relogio=patch.object(app,'agora_brasilia',side_effect=lambda agora=None:original(agora if agora is not None else hoje))
        self.relogio.start()
        self.at=AppTest.from_file(str(arquivo),default_timeout=10)
        # Desde o layout 2027 o app exige entrada (nome + e-mail); os testes já começam dentro, como Rodolfo.
        self.entrar_como('Rodolfo Brandão')

    def tearDown(self):
        self.relogio.stop();self.mock.stop();self.temp.cleanup()

    def test_link_do_cartao_de_horarios_mantem_o_login(self):
        # Caso real: entrou, foi ao Início e clicou numa sessão do cartão; o link recarrega a página.
        import re
        from urllib.parse import parse_qs, urlparse
        self.run_ok()
        cartao=next(m.value for m in self.at.markdown if '<section class="race-weekend"' in m.value)
        href=re.search(r'href="(\?[^"]+)"',cartao).group(1).replace('&amp;','&')
        parametros={k:v[0] for k,v in parse_qs(urlparse(href).query).items()}
        self.assertEqual(app.participante_do_token(parametros['r']),'Rodolfo Brandão')
        # Página recarregada: sessão nova, só com o endereço do link.
        novo=AppTest.from_file(self.at._script_path,default_timeout=10)
        for chave,valor in parametros.items():
            novo.query_params[chave]=valor
        novo.run()
        self.assertFalse(novo.exception)
        self.assertEqual(novo.session_state['participante'],'Rodolfo Brandão')
        self.assertEqual(novo.session_state['participante_email'],app.emails_autorizados['Rodolfo Brandão'])
        self.assertEqual(novo.radio(key='navegacao').value,'Fórmula 1')
        self.assertNotIn('r',novo.query_params)   # o passe sai do endereço
        # Passe adulterado não entra: volta para a tela do e-mail, mas ainda guarda o destino.
        falso=AppTest.from_file(self.at._script_path,default_timeout=10)
        for chave,valor in {**parametros,'r':parametros['r'][:-1]+('0' if parametros['r'][-1]!='0' else '1')}.items():
            falso.query_params[chave]=valor
        falso.run()
        self.assertNotIn('participante',falso.session_state)
        self.assertTrue(any(t.key=='entrada_email' for t in falso.text_input))
        # Antes de entrar, os links não levam passe nenhum.
        anonimo=AppTest.from_file(self.at._script_path,default_timeout=10);anonimo.run()
        cartao=next(m.value for m in anonimo.markdown if '<section class="race-weekend"' in m.value)
        self.assertNotIn('r=',re.search(r'href="(\?[^"]+)"',cartao).group(1))

    def quadros(self,at):
        return [no.proto.srcdoc for no in at.get('iframe')]

    def test_lembra_o_login_no_aparelho_e_esquece_ao_sair(self):
        import re
        self.run_ok()
        # Logado: o passe do próprio participante vai para um cookie do navegador, uma vez por sessão.
        gravar=[q for q in self.quadros(self.at) if 'd.cookie' in q and 'limpar = false' in q]
        self.assertTrue(gravar)
        passe=re.search(r'token = "([^"]+)"',gravar[0]).group(1)
        self.assertEqual(app.participante_do_token(passe),'Rodolfo Brandão')
        self.assertIn(f'Max-Age={app.VALIDADE_RETORNO}',gravar[0])
        self.ir_para('Classificação')
        self.assertNotIn(passe,''.join(self.quadros(self.at)))
        # Voltar, atualizar ou reabrir a aba: sessão nova, e o navegador manda o cookie sozinho.
        with patch.object(app,'_cookie_lembrete',return_value=passe):
            novo=AppTest.from_file(self.at._script_path,default_timeout=10);novo.run()
            self.assertFalse(novo.exception)
            self.assertEqual(novo.session_state['participante'],'Rodolfo Brandão')
            self.assertEqual(novo.session_state['participante_email'],app.emails_autorizados['Rodolfo Brandão'])
            self.assertEqual(novo.radio(key='navegacao').value,'Início')
            # Sair esquece o aparelho e não volta a entrar com o cookie antigo desta mesma aba.
            next(b for b in novo.button if b.key=='sair').click();novo.run()
            self.assertNotIn('participante',novo.session_state)
            self.assertTrue(any('limpar = true' in q for q in self.quadros(novo)))
            novo.run()
            self.assertNotIn('participante',novo.session_state)
            self.assertTrue(any(t.key=='entrada_email' for t in novo.text_input))
        # Sem cookie: tela do e-mail, sem nenhum script de cookie.
        vazio=AppTest.from_file(self.at._script_path,default_timeout=10);vazio.run()
        self.assertNotIn('participante',vazio.session_state)
        self.assertFalse(any('d.cookie' in q for q in self.quadros(vazio)))
        # Cookie vencido ou adulterado: não entra e o cookie é apagado.
        for ruim in (app.token_retorno('Rodolfo Brandão',app.time.time()-app.VALIDADE_RETORNO-60),passe[:-2]+'zz'):
            with patch.object(app,'_cookie_lembrete',return_value=ruim):
                velho=AppTest.from_file(self.at._script_path,default_timeout=10);velho.run()
            self.assertNotIn('participante',velho.session_state)
            self.assertTrue(any('limpar = true' in q for q in self.quadros(velho)))

    def entrar_como(self,nome,senha_admin_confirmada=True):
        self.at.session_state['participante']=nome
        self.at.session_state['participante_email']=app.emails_autorizados[nome]
        # Por padrão simula um aparelho onde o administrador já confirmou a senha (lembrada por 7 dias).
        if senha_admin_confirmada and app.eh_administrador(nome):
            self.at.session_state['admin_liberado']=nome
        elif 'admin_liberado' in self.at.session_state:
            del self.at.session_state['admin_liberado']

    def ir_para(self,menu):
        self.at.radio(key='navegacao').set_value(menu);self.run_ok()

    def abrir_mapa(self):
        self.ir_para('Classificação')
        self.at.radio(key='painel_classificacao').set_value('Estratégia');self.run_ok()
        self.at.radio(key='painel_classificacao_mais').set_value('Mapa de ultrapassagens');self.run_ok()

    def abrir_painel(self,painel):
        area=next(a for a,paineis in app.GRUPOS_ADMIN.items() if painel in paineis)
        self.at.radio(key='admin_grupo').set_value(area);self.run_ok()
        self.at.radio(key=f'admin_painel_{area}').set_value(painel);self.run_ok()

    def run_ok(self):
        # AppTest 1.31 não aplica format_func ao serializar o valor de selectbox.
        # O navegador envia índices; sincronizar os rótulos reproduz esse comportamento.
        for campo in self.at.selectbox:
            valor=campo.value
            if isinstance(valor,str) and valor not in campo.options:
                rotulo=app.rotulo_piloto(valor)
                if rotulo in campo.options:
                    campo.select_index(campo.options.index(rotulo))
        self.at.run()
        self.assertEqual(len(self.at.exception),0,str(self.at.exception))

    def test_telas_e_grid_isolado(self):
        self.run_ok()
        self.ir_para('Palpitar')
        self.assertEqual(self.at.session_state['envio_gp'],'Brasil')
        self.assertFalse(any(x.key in ('envio_gp','envio_tipo') for x in self.at.selectbox))   # GP e sessões fixos, sem escolha
        # Pole e corrida já abertas juntas, cada campo com o valor do acerto.
        self.assertTrue(any(x.label.startswith('Pole position') and '100 pts' in x.label for x in self.at.selectbox))
        p1=next(x for x in self.at.selectbox if x.label.startswith('1º colocado'))
        self.assertIn('150 pts',p1.label)
        # Lista por equipe no Palpitar, com a equipe ao lado do nome.
        self.assertEqual(p1.options[1:5],['Kimi Antonelli · Mercedes','George Russell · Mercedes',
                                          'Lewis Hamilton · Ferrari','Charles Leclerc · Ferrari'])
        self.assertEqual(p1.options[-1],'Nenhum / Outro')
        self.assertTrue(any(x.label.startswith('1º abandono') and '200 pts' in x.label for x in self.at.selectbox))
        self.assertTrue(any('Top 10 exato: +600 pts' in m.value for m in self.at.markdown))
        self.assertEqual(p1.value,'Max Verstappen')
        # Outra pessoa que entra não vê o grid do Rodolfo.
        self.entrar_como('George Fleury');self.run_ok()
        p1=next(x for x in self.at.selectbox if x.label.startswith('1º colocado'))
        self.assertEqual(p1.value,'')
        self.assertFalse(any(s.key=='usuario_enviar' for s in self.at.selectbox))   # não dá mais para escolher outro nome
        for menu in ['Início','Meus palpites','Classificação']:
            self.ir_para(menu)
        self.entrar_como('Rodolfo Brandão');self.run_ok()
        self.ir_para('Administrador')   # administrador entra sem senha
        for painel in ['Histórico','Homologar resultado','Gabaritos salvos','Excluir registro','Auditoria e edição']:
            self.abrir_painel(painel)

    def test_sprint_admin_e_gabarito(self):
        self.run_ok()
        self.at.radio(key='navegacao').set_value('Administrador');self.run_ok()
        pass  # administrador entra sem senha
        self.abrir_painel('Auditoria e edição')
        self.at.selectbox(key='adm_usuario').select('Rodolfo Brandão');self.run_ok()
        self.at.selectbox(key='adm_gp').select('China');self.run_ok()
        self.at.selectbox(key='adm_tipo').select('Corrida Sprint');self.run_ok()
        self.assertEqual(len([s for s in self.at.selectbox if s.label.endswith('colocado')]),8)
        self.abrir_painel('Homologar resultado')
        self.at.selectbox(key='gabarito_gp').select('China');self.run_ok()
        self.at.selectbox(key='gabarito_tipo').select('Corrida Sprint');self.run_ok()
        self.assertEqual(len([s for s in self.at.selectbox if s.label.endswith('colocado')]),8)


    def test_entrada_valida_email_e_envio_mantem_schema(self):
        # Sem entrada: só a tela de entrada aparece, sem menu nem palpite.
        for chave in ('participante','participante_email'):
            del self.at.session_state[chave]
        self.run_ok()
        self.assertFalse(any(r.key=='navegacao' for r in self.at.radio))
        self.assertFalse(any('Gravar meus palpites' in b.label for b in self.at.button))
        self.assertFalse(any(s.key=='entrada_nome' for s in self.at.selectbox))   # só o e-mail, sem escolher nome
        self.at.text_input(key='entrada_email').set_value('incorreto@example.test')
        next(b for b in self.at.button if b.label=='Entrar no bolão').click();self.run_ok()
        self.assertTrue(any('E-mail não encontrado' in e.value for e in self.at.error))
        self.assertFalse(any(r.key=='navegacao' for r in self.at.radio))
        # O e-mail sozinho identifica a pessoa, mesmo com maiúsculas e espaços sobrando.
        self.at.text_input(key='entrada_email').set_value('  '+app.emails_autorizados['Rodolfo Brandão'].upper()+' ')
        next(b for b in self.at.button if b.label=='Entrar no bolão').click();self.run_ok()
        self.assertEqual(self.at.radio(key='navegacao').value,'Início')
        self.assertEqual(self.at.session_state['participante'],'Rodolfo Brandão')
        self.ir_para('Palpitar')
        self.escolher('1º colocado','Lando Norris')
        with patch.object(app,'guardar_dados',return_value=True) as salvar, \
             patch.object(app,'enviar_recibo_email',return_value=True) as email:
            next(b for b in self.at.button if 'Gravar meus palpites' in b.label).click();self.run_ok()
            salvar.assert_called_once();email.assert_called_once()
            dados=salvar.call_args.args[0]
            self.assertEqual(set(dados), {'Data_Envio','GP','Tipo','Usuario','Equipe',*app.CAMPOS_PALPITE})
            self.assertEqual(dados['Usuario'],'Rodolfo Brandão')
            self.assertEqual(email.call_args.args[1],app.emails_autorizados['Rodolfo Brandão'])   # comprovante para o e-mail da entrada

    def test_simulador_usa_so_sessoes_apuradas_dos_rivais(self):
        base=dict.fromkeys(app.CAMPOS_PALPITE,'')
        self.gabaritos=pd.DataFrame([{'GP':'México','Tipo':'Corrida Principal',**base,'P1':'Max Verstappen','P2':'Lando Norris'},
                                     {'GP':'México','Tipo':'Classificação Principal (Pole)',**base,'Pole':'Max Verstappen'}])
        self.palpites=pd.DataFrame([
            app._dados_palpite('Rodolfo Brandão','México','Corrida Principal',{**base,'P1':'Lando Norris'}),
            app._dados_palpite('George Fleury','México','Corrida Principal',{**base,'P1':'Lando Norris','P2':'Max Verstappen'}),
            app._dados_palpite('George Fleury','Brasil','Corrida Principal',{**base,'P1':'Rafael Câmara'}),   # sessão aberta: nunca aparece
            app._dados_palpite('Rodolfo Brandão','Brasil','Corrida Principal',{**base,'P1':'Max Verstappen'})])
        self.run_ok();self.ir_para('Classificação')
        self.at.radio(key='painel_classificacao').set_value('Estratégia');self.run_ok()
        self.assertEqual(self.at.radio(key='painel_classificacao_mais').value,'Simulador da corrida')
        self.assertTrue(any('Quem ainda pode ser campeão' in m.value for m in self.at.markdown))
        self.at.radio(key='sim_tipo_Brasil').set_value('Corrida Principal');self.run_ok()
        self.at.selectbox(key='sim_rival_nome').select('George Fleury');self.run_ok()
        textos=' '.join(c.value for c in self.at.caption)+' '+' '.join(m.value for m in self.at.markdown)
        self.assertIn('1º colocado: Lando Norris',textos)               # costume vem da corrida apurada (México)
        self.assertNotIn('Rafael Câmara',textos)                          # o palpite aberto do rival não vaza
        self.assertIn('Inverteu 1º e 2º',textos)
        # Resultado imaginado = o palpite do Rodolfo (Verstappen vence): ele faz 150, George (costume: Norris) faz 0.
        self.assertTrue(any('Você +150 · George Fleury +0' in m.value for m in self.at.markdown))

    def test_horarios_aparecem_antes_da_entrada(self):
        for chave in ('participante','participante_email'):
            del self.at.session_state[chave]
        self.run_ok()
        self.assertTrue(any('race-weekend' in m.value and 'HORÁRIOS DAS SESSÕES' in m.value for m in self.at.markdown))
        self.assertTrue(any(b.label=='Entrar no bolão' for b in self.at.button))
        self.assertFalse(any(r.key=='navegacao' for r in self.at.radio))
        self.at.session_state['entrada_bloqueada_ate']=app.agora_brasilia()+app.timedelta(minutes=2)
        self.run_ok()   # mesmo com a entrada bloqueada, os horários continuam visíveis
        self.assertTrue(any('race-weekend' in m.value for m in self.at.markdown))

    def test_entrada_bloqueia_apos_tentativas_e_sair_volta_para_entrada(self):
        for chave in ('participante','participante_email'):
            del self.at.session_state[chave]
        self.run_ok()
        for _ in range(app.MAX_TENTATIVAS_ENTRADA):
            self.at.text_input(key='entrada_email').set_value('errado@example.test')
            next(b for b in self.at.button if b.label=='Entrar no bolão').click();self.run_ok()
        self.run_ok()
        self.assertTrue(any('Muitas tentativas' in w.value for w in self.at.warning))
        self.assertFalse(any(b.label=='Entrar no bolão' for b in self.at.button))
        del self.at.session_state['entrada_bloqueada_ate']   # passados os 2 minutos de espera
        self.entrar_como('Rodolfo Brandão');self.run_ok()
        self.at.button(key='sair').click();self.run_ok()
        self.assertFalse(any(r.key=='navegacao' for r in self.at.radio))
        self.assertTrue(any(b.label=='Entrar no bolão' for b in self.at.button))

    def test_inicio_mostra_palpites_abertos_posicao_e_ultimo_resultado(self):
        self.gabaritos=pd.DataFrame([{'GP':'México','Tipo':'Corrida Principal',**dict.fromkeys(app.CAMPOS_PALPITE,''),'P1':'Max Verstappen','VoltaRapida':'Lando Norris'},
                                     {'GP':'México','Tipo':'Classificação Principal (Pole)','Pole':'Max Verstappen'}])
        self.palpites=pd.DataFrame([app._dados_palpite('Rodolfo Brandão','México','Corrida Principal',{**dict.fromkeys(app.CAMPOS_PALPITE,''),'P1':'Max Verstappen'}),
                                    app._dados_palpite('Rodolfo Brandão','Brasil','Classificação Principal (Pole)',{**dict.fromkeys(app.CAMPOS_PALPITE,''),'Pole':'Lando Norris'})])
        self.run_ok()
        html=' '.join(m.value for m in self.at.markdown)
        self.assertIn('SEUS PALPITES ABERTOS',html)
        self.assertIn('GP Brasil · Classificação Principal (Pole)',html); self.assertIn('Palpite enviado',html)
        self.assertIn('GP Brasil · Corrida Principal',html); self.assertIn('Falta palpitar',html)
        self.assertIn('Sua posição',html); self.assertIn('ranking-me',html)
        self.assertIn('Último resultado · GP México',html); self.assertIn('Lando Norris',html)
        # O botão leva direto à sessão que falta palpitar.
        self.at.button(key='inicio_palpitar').click();self.run_ok()
        self.assertEqual(self.at.radio(key='navegacao').value,'Palpitar')
        self.assertEqual(self.at.session_state['envio_gp'],'Brasil')
        self.assertTrue(any(x.label.startswith('1º colocado') for x in self.at.selectbox))   # corrida já aberta para preencher

    def test_meus_palpites_mostra_so_os_do_participante_sem_pedir_email(self):
        self.palpites=pd.concat([self.palpites,pd.DataFrame([app._dados_palpite('George Fleury','Brasil','Corrida Principal',{**dict.fromkeys(app.CAMPOS_PALPITE,''),'P1':'Lando Norris'})])],ignore_index=True)
        self.run_ok();self.ir_para('Meus palpites')
        self.assertFalse(any(t.key=='entrada_email' for t in self.at.text_input))
        df=self.at.dataframe[0].value
        self.assertEqual(df['P1'].tolist(),['Max Verstappen'])



    def test_email_teste_removido_e_fotos_exigem_autenticacao(self):
        with patch.object(app,'enviar_email_teste') as enviar:
            self.run_ok()
            self.at.radio(key='navegacao').set_value('Administrador');self.run_ok()
            self.assertTrue(any(r.key=='admin_grupo' for r in self.at.radio))   # administrador entra sem senha
            self.assertFalse(any('Comprovantes por e-mail' in e.label for e in self.at.get('expander')))
            self.assertFalse(any(b.label=='Enviar e-mail de teste' for b in self.at.button))
            self.assertIn('Gerenciar fotos',app.GRUPOS_ADMIN['Aparência'])
            self.abrir_painel('Gerenciar fotos')
            self.assertEqual(self.at.radio(key='fotos_categoria').value,'Palpiteiros')
            next(b for b in self.at.button if b.label=='Salvar foto').click();self.run_ok()
            self.assertTrue(any('Selecione a nova foto' in w.value for w in self.at.warning))
            self.at.radio(key='fotos_categoria').set_value('Pilotos');self.run_ok()
            self.at.selectbox(key='fotos_nome_Pilotos').select('Ryo Hirakawa');self.run_ok()
            enviar.assert_not_called()

    def test_admin_restaurar_foto_atualiza_galeria_sem_alterar_palpite(self):
        chave=('Palpiteiros',app.chave_nome_foto('Rodolfo Brandão'))
        fotos={chave:app.arte_f1('capacete')}
        def salvar(categoria,nome,conteudo=None):
            self.assertEqual((categoria,nome,conteudo),('Palpiteiros','Rodolfo Brandão',None))
            fotos.clear()
            return True
        with patch.object(app,'carregar_fotos_personalizadas',return_value=fotos),patch.object(app,'salvar_foto_administrada',side_effect=salvar) as gravar,patch.object(app,'guardar_dados') as palpites:
            self.run_ok();self.at.radio(key='navegacao').set_value('Administrador');self.run_ok()
            pass  # administrador entra sem senha
            self.abrir_painel('Gerenciar fotos')
            self.at.selectbox(key='fotos_nome_Palpiteiros').select('Rodolfo Brandão');self.run_ok()
            self.at.button(key='restaurar_foto_Palpiteiros_Rodolfo Brandão').click();self.run_ok()
            gravar.assert_called_once();palpites.assert_not_called()
            self.assertTrue(any('Imagem padrão de Rodolfo Brandão restaurada' in x.value for x in self.at.success))
            self.assertTrue(self.at.button(key='restaurar_foto_Palpiteiros_Rodolfo Brandão').disabled)

    def escolher(self,inicio_rotulo,opcao):
        campo=next(x for x in self.at.selectbox if x.label.startswith(inicio_rotulo))
        campo.select_index(next(i for i,o in enumerate(campo.options) if o.startswith(opcao)));self.run_ok()

    def test_grava_pole_e_corrida_juntas_e_so_o_que_mudou(self):
        self.run_ok();self.ir_para('Palpitar')
        with patch.object(app,'guardar_dados',return_value=True) as salvar,patch.object(app,'enviar_recibo_email',return_value=True):
            next(b for b in self.at.button if 'Gravar meus palpites' in b.label).click();self.run_ok()
            salvar.assert_not_called()
            self.assertTrue(any('Nada mudou' in x.value for x in self.at.info))
            self.escolher('Pole position','Lando Norris')
            self.escolher('1º colocado','Lando Norris')
            next(b for b in self.at.button if 'Gravar meus palpites' in b.label).click();self.run_ok()
            self.assertEqual([c.args[0]['Tipo'] for c in salvar.call_args_list],['Classificação Principal (Pole)','Corrida Principal'])
            self.assertEqual(salvar.call_args_list[0].args[0]['Pole'],'Lando Norris')
            self.assertEqual(salvar.call_args_list[1].args[0]['P1'],'Lando Norris')

    def test_piloto_repetido_nas_posicoes_bloqueia_a_gravacao(self):
        self.run_ok();self.ir_para('Palpitar')
        with patch.object(app,'guardar_dados',return_value=True) as salvar,patch.object(app,'enviar_recibo_email',return_value=True):
            self.escolher('Pole position','Lando Norris')
            self.escolher('1º colocado','Lando Norris')
            self.escolher('2º colocado','Lando Norris')      # passou para 2º e esqueceu de trocar o 1º
            self.escolher('Melhor volta','Lando Norris')      # especial pode repetir
            self.assertTrue(any('Lando Norris está em 1º e 2º' in e.value for e in self.at.error))
            next(b for b in self.at.button if 'Gravar meus palpites' in b.label).click();self.run_ok()
            salvar.assert_not_called()                         # nem a pole é gravada sozinha
            self.assertTrue(any('Palpite não gravado' in e.value for e in self.at.error))
            self.escolher('1º colocado','Max Verstappen')
            self.assertFalse(any('repetido' in e.value for e in self.at.error))
            next(b for b in self.at.button if 'Gravar meus palpites' in b.label).click();self.run_ok()
            self.assertEqual(salvar.call_count,2)
            corrida=salvar.call_args_list[1].args[0]
            self.assertEqual((corrida['P1'],corrida['P2'],corrida['VoltaRapida']),('Max Verstappen','Lando Norris','Lando Norris'))

    def test_admin_resultados_no_whatsapp(self):
        base=dict.fromkeys(app.CAMPOS_PALPITE,'')
        self.gabaritos=pd.DataFrame([{'GP':'Brasil','Tipo':'Corrida Principal',**base,'P1':'Max Verstappen'}])
        self.run_ok();self.at.radio(key='navegacao').set_value('Administrador');self.run_ok()
        pass  # administrador entra sem senha
        self.abrir_painel('Resultados no WhatsApp')
        self.assertEqual(self.at.selectbox(key='wa_resultado_gp').value,'Brasil')
        textos=[c.value for c in self.at.code]
        self.assertEqual(len(textos),3)
        self.assertIn('🇧🇷 GP DO BRASIL',textos[0]); self.assertIn('*Rodolfo Brandão* — 150 pts',textos[0])
        self.assertIn('CLASSIFICAÇÃO GERAL',textos[1]); self.assertIn('CLASSIFICAÇÃO DE EQUIPES',textos[2])
        self.assertTrue(any('ainda tem sessão sem gabarito' in w.value for w in self.at.warning))   # pole do Brasil não homologada
        botoes=self.at.get('link_button')
        self.assertEqual(len(botoes),3)
        self.assertTrue(all(b.proto.url.startswith('https://wa.me/?text=') for b in botoes))
        self.assertEqual(len(self.at.get('image')),1)                                  # prévia do pódio
        self.assertTrue(any(b.proto.label=='⬇️ Baixar a imagem' for b in self.at.get('download_button')))

    def test_botao_do_manual_em_pdf_na_barra_lateral(self):
        pdf=Path(self.temp.name)/'Manual_Palpites_2027.pdf';pdf.write_bytes(b'%PDF-1.7 manual de teste')
        with patch.object(app,'ARQUIVO_MANUAL_PDF',pdf):
            self.run_ok()
            botoes=[b for b in self.at.get('download_button') if b.proto.label=='📘 Baixar o manual completo (PDF)']
            self.assertEqual(len(botoes),1)
        # Sem o arquivo no repositório, o botão simplesmente não aparece (o app não quebra).
        with patch.object(app,'ARQUIVO_MANUAL_PDF',Path(self.temp.name)/'nao_existe.pdf'):
            self.run_ok()
            self.assertFalse([b for b in self.at.get('download_button') if 'manual' in b.proto.label])

    def test_manual_pdf_e_encontrado_na_pasta_fotos(self):
        raiz=Path(self.temp.name)/'repo';(raiz/'fotos').mkdir(parents=True)
        (raiz/'fotos'/'Manual_Palpites_2027.pdf').write_bytes(b'%PDF')
        with patch.object(app,'__file__',str(raiz/'app.py')):
            self.assertEqual(app._localizar_manual_pdf(),raiz/'fotos'/'Manual_Palpites_2027.pdf')
            (raiz/'fotos'/'Manual_Palpites_2027.pdf').unlink();(raiz/'Manual_Palpites_2027.pdf').write_bytes(b'%PDF')
            self.assertEqual(app._localizar_manual_pdf(),raiz/'Manual_Palpites_2027.pdf')

    def test_senha_do_administrador_pedida_uma_vez_por_aparelho(self):
        import re
        self.entrar_como('Rodolfo Brandão',senha_admin_confirmada=False);self.run_ok()
        self.ir_para('Administrador')
        self.assertFalse(any(r.key=='admin_grupo' for r in self.at.radio))          # painel ainda fechado
        self.at.text_input(key='senha_admin').set_value('errada')
        next(b for b in self.at.button if b.label=='Entrar no painel').click();self.run_ok()
        self.assertTrue(any('incorreta' in e.value for e in self.at.error))
        self.assertFalse(any(r.key=='admin_grupo' for r in self.at.radio))
        self.at.text_input(key='senha_admin').set_value(app.SENHA_ADMIN_LEGADA)
        next(b for b in self.at.button if b.label=='Entrar no painel').click();self.run_ok()
        self.assertTrue(any(r.key=='admin_grupo' for r in self.at.radio))
        # O aparelho guarda um passe de administrador (cookie de 7 dias), só desta pessoa.
        quadro=next(q for q in self.quadros(self.at) if 'bolao_f1_admin' in q and 'limpar = false' in q)
        passe=re.search(r'token = "([^"]+)"',quadro).group(1)
        self.assertTrue(app.admin_do_token(passe,'Rodolfo Brandão'))
        self.assertFalse(app.admin_do_token(passe,'Fabrício Abe'))
        self.assertFalse(app.admin_do_token(app.token_retorno('Rodolfo Brandão'),'Rodolfo Brandão'))   # passe de login não serve
        self.assertFalse(app.admin_do_token(app.token_admin('Rodolfo Brandão',app.time.time()-app.VALIDADE_RETORNO-60),'Rodolfo Brandão'))
        # Página recarregada (sessão nova) com o cookie: abre o painel sem pedir a senha.
        cookies={app.CHAVE_LEMBRETE:app.token_retorno('Rodolfo Brandão'),app.CHAVE_ADMIN:passe}
        with patch.object(app,'_cookie_lembrete',side_effect=lambda chave=app.CHAVE_LEMBRETE:cookies.get(chave)):
            novo=AppTest.from_file(self.at._script_path,default_timeout=10);novo.run()
            novo.radio(key='navegacao').set_value('Administrador');novo.run()
            self.assertTrue(any(r.key=='admin_grupo' for r in novo.radio))
            self.assertFalse(any(t.key=='senha_admin' for t in novo.text_input))
            # Sair esquece os dois cookies e, nesta aba, a senha volta a ser pedida.
            next(b for b in novo.button if b.key=='sair').click();novo.run()
            self.assertTrue(any('bolao_f1_admin' in q and 'limpar = true' in q for q in self.quadros(novo)))
        # Passe de administrador do Rodolfo num aparelho onde quem entrou foi o Fabrício: senha pedida.
        cookies={app.CHAVE_LEMBRETE:app.token_retorno('Fabrício Abe'),app.CHAVE_ADMIN:passe}
        with patch.object(app,'_cookie_lembrete',side_effect=lambda chave=app.CHAVE_LEMBRETE:cookies.get(chave)):
            outro=AppTest.from_file(self.at._script_path,default_timeout=10);outro.run()
            self.assertEqual(outro.session_state['participante'],'Fabrício Abe')
            outro.radio(key='navegacao').set_value('Administrador');outro.run()
            self.assertTrue(any(t.key=='senha_admin' for t in outro.text_input))

    def test_aba_administrador_so_para_administradores_e_sem_senha(self):
        # Rodolfo (administrador, senha já confirmada neste aparelho): a aba aparece e abre direto.
        self.run_ok()
        self.assertIn('Administrador',self.at.radio(key='navegacao').options)
        self.ir_para('Administrador')
        self.assertFalse(any('Senha' in t.label for t in self.at.text_input))
        self.assertTrue(any(r.key=='admin_grupo' for r in self.at.radio))
        # Outro participante: a aba nem aparece. Se a sessão ainda tinha "Administrador" guardado, volta para o Início.
        self.entrar_como('Maikon Miranda');self.at.session_state['navegacao']='Administrador';self.run_ok()
        self.assertNotIn('Administrador',self.at.radio(key='navegacao').options)
        self.assertEqual(self.at.radio(key='navegacao').value,'Início')
        self.assertFalse(any(r.key=='admin_grupo' for r in self.at.radio))
        # Fabrício também é administrador.
        self.entrar_como('Fabrício Abe');self.run_ok()
        self.assertIn('Administrador',self.at.radio(key='navegacao').options)
        self.assertEqual(app.administradores(),{'Rodolfo Brandão','Fabrício Abe'})
        # Dá para trocar a lista pelo Render, sem mexer no código; nome inexistente é ignorado.
        with patch.dict(app.os.environ,{'ADMINISTRADORES':'Maikon Miranda, Fulano Inventado'}):
            self.assertEqual(app.administradores(),{'Maikon Miranda'})
            self.assertFalse(app.eh_administrador('Rodolfo Brandão'))
        self.assertFalse(app.eh_administrador(''))

    def test_passe_de_retorno_assinado_e_com_validade(self):
        agora=1_800_000_000
        passe=app.token_retorno('Rodolfo Brandão',agora)
        self.assertEqual(app.participante_do_token(passe,agora+60),'Rodolfo Brandão')
        self.assertEqual(app.participante_do_token(passe,agora+app.VALIDADE_RETORNO),'Rodolfo Brandão')
        self.assertIsNone(app.participante_do_token(passe,agora+app.VALIDADE_RETORNO+1))   # vencido
        self.assertIsNone(app.participante_do_token(passe,agora-10))                       # do futuro
        conteudo,assinatura=passe.rsplit('.',1)
        outro=app.token_retorno('George Fleury',agora).rsplit('.',1)[0]
        self.assertIsNone(app.participante_do_token(f'{outro}.{assinatura}',agora))         # troca de nome
        for lixo in ('','sem-ponto','a.b',None,'%%%.abc',passe+'x'):
            self.assertIsNone(app.participante_do_token(lixo,agora))
        self.assertIsNone(app.participante_do_token(app.token_retorno('Fulano de Fora',agora),agora))

    def test_participante_pelo_email_exige_um_unico_dono(self):
        email=app.emails_autorizados['Rodolfo Brandão']
        self.assertEqual(app.participante_pelo_email(email),'Rodolfo Brandão')
        for vazio in ('','   ',None):
            self.assertIsNone(app.participante_pelo_email(vazio))
        self.assertIsNone(app.participante_pelo_email('ninguem@example.test'))
        # Se um dia dois participantes tiverem o mesmo e-mail, ninguém entra por ele (não dá para saber quem é).
        with patch.dict(app.emails_autorizados,{'George Fleury':email}):
            self.assertIsNone(app.participante_pelo_email(email))

    def test_pilotos_repetidos_so_nas_posicoes(self):
        valores={**dict.fromkeys(app.CAMPOS_PALPITE,''),'P1':'A','P3':'A','P2':'B','VoltaRapida':'B','PrimeiroAbandono':'B'}
        self.assertEqual(app.pilotos_repetidos('Corrida Principal',valores),{'A':['1º','3º']})
        self.assertEqual(app.pilotos_repetidos('Corrida Sprint',{**valores,'P9':'B'}),{'A':['1º','3º']})   # P9 não existe na sprint
        self.assertEqual(app.pilotos_repetidos('Classificação Principal (Pole)',valores),{})

    def test_falha_no_email_preserva_confirmacao_do_palpite_salvo(self):
        self.run_ok()
        self.ir_para('Palpitar')
        self.escolher('Pole position','Lando Norris')
        with patch.object(app,'guardar_dados',return_value=True) as salvar,patch.object(app,'enviar_recibo_email',return_value=False) as enviar:
            next(b for b in self.at.button if 'Gravar meus palpites' in b.label).click();self.run_ok()
            salvar.assert_called_once();enviar.assert_called_once()
            self.assertTrue(any('gravado com sucesso' in x.value for x in self.at.success))
            self.assertTrue(any('não é necessário enviar o palpite novamente' in x.value for x in self.at.warning))

    def abrir_homologacao_corrida(self):
        self.run_ok()
        self.at.radio(key='navegacao').set_value('Administrador');self.run_ok()
        pass  # administrador entra sem senha
        self.abrir_painel('Homologar resultado')
        self.at.selectbox(key='gabarito_gp').select('Brasil');self.run_ok()
        self.at.selectbox(key='gabarito_tipo').select('Corrida Principal');self.run_ok()

    def test_apuracao_dispara_apos_salvar_gabarito_e_nao_no_rerun(self):
        eventos=[]
        def salvar(*args,**kwargs):eventos.append('salvar');return True
        def disparar(*args,**kwargs):eventos.append('email');return {'gp':'Brasil','aceitos':1}
        with patch.object(app,'BREVO_API_KEY','chave-ficticia'),patch.object(app,'guardar_dados',side_effect=salvar),patch.object(app,'disparar_apuracao_com_progresso',side_effect=disparar) as enviar:
            self.abrir_homologacao_corrida()
            self.assertTrue(next(c for c in self.at.checkbox if c.label.startswith('Enviar apuração')).value)
            enviar.assert_not_called()
            next(b for b in self.at.button if b.label=='Salvar / atualizar gabarito oficial').click();self.run_ok()
            self.assertEqual(eventos,['salvar','email'])
            self.assertTrue(any('e-mails aceitos pelo Brevo' in m.value for m in self.at.success))
            self.run_ok();enviar.assert_called_once_with('Brasil')

    def test_gabarito_sem_salvar_ou_envio_desmarcado_nao_dispara(self):
        with patch.object(app,'BREVO_API_KEY','chave-ficticia'),patch.object(app,'guardar_dados',return_value=False) as salvar,patch.object(app,'disparar_apuracao_com_progresso') as enviar:
            self.abrir_homologacao_corrida()
            next(b for b in self.at.button if b.label=='Salvar / atualizar gabarito oficial').click();self.run_ok()
            enviar.assert_not_called()
            salvar.return_value=True
            next(c for c in self.at.checkbox if c.label.startswith('Enviar apuração')).uncheck()
            next(b for b in self.at.button if b.label=='Salvar / atualizar gabarito oficial').click();self.run_ok()
            enviar.assert_not_called()

    def test_previa_de_apuracao_nao_envia_nem_altera_registros(self):
        self.palpites=self.palpites.assign(GP='México',P1='George Russell')
        self.gabaritos=pd.concat([self.gabaritos,pd.DataFrame([{'GP':'México','Tipo':'Corrida Principal','P1':'George Russell'}])],ignore_index=True)
        with patch.object(app,'_enviar_email_brevo') as enviar,patch.object(app,'guardar_dados') as salvar:
            self.run_ok();self.at.radio(key='navegacao').set_value('Administrador');self.run_ok()
            pass  # administrador entra sem senha
            self.abrir_painel('E-mails de apuração')
            self.assertTrue(any(m.label=='Total apurado no GP' and m.value=='150' for m in self.at.metric))
            enviar.assert_not_called();salvar.assert_not_called()

    def test_reset_na_auditoria_exige_confirmacao_e_nao_precisa_escolher_participante(self):
        self.gabaritos=self.gabaritos.assign(GP='Brasil')
        with patch.object(app,'resetar_gabarito_gp',return_value={'ok':True,'removidos':1}) as resetar:
            self.run_ok();self.at.radio(key='navegacao').set_value('Administrador');self.run_ok()
            self.assertFalse(any(c.key=='exibir_reset_gabarito' for c in self.at.checkbox))
            pass  # administrador entra sem senha
            self.abrir_painel('Auditoria e edição')
            self.at.checkbox(key='exibir_reset_gabarito').check();self.run_ok()
            self.at.selectbox(key='reset_gabarito_gp').select('Brasil');self.run_ok()
            self.assertTrue(self.at.button(key='executar_reset_Brasil').disabled)
            resetar.assert_not_called()
            self.at.checkbox(key='confirmar_reset_Brasil').check();self.run_ok()
            self.at.button(key='executar_reset_Brasil').click();self.run_ok()
            resetar.assert_called_once_with('Brasil',app.assinatura_gabarito_gp(self.gabaritos,'Brasil'))
            self.assertTrue(any('Palpites preservados' in m.value for m in self.at.success))

    def test_reset_disponivel_mesmo_sem_palpites_cadastrados(self):
        self.palpites=pd.DataFrame()
        self.run_ok();self.at.radio(key='navegacao').set_value('Administrador');self.run_ok()
        pass  # administrador entra sem senha
        self.abrir_painel('Auditoria e edição')
        self.at.checkbox(key='exibir_reset_gabarito').check();self.run_ok()
        self.assertTrue(any(s.key=='reset_gabarito_gp' for s in self.at.selectbox))

    def test_pole_homologada_mantem_gp_e_abre_formulario_da_corrida(self):
        self.gabaritos=pd.DataFrame([{'GP':'Brasil','Tipo':'Classificação Principal (Pole)','Pole':'Lewis Hamilton'}])
        with patch.object(app,'agora_brasilia',return_value=app.fuso_br.localize(app.datetime(2026,11,4,12))):
            self.run_ok();self.ir_para('Palpitar')
            self.assertEqual(self.at.session_state['envio_gp'],'Brasil')
            self.assertFalse(any(x.label.startswith('Pole position') for x in self.at.selectbox))   # pole fechada: sem campo
            self.assertTrue(any(x.label.startswith('1º colocado') for x in self.at.selectbox))
            self.assertTrue(any('Gravar meus palpites' in b.label for b in self.at.button))

    def test_gp_homologado_sai_da_lista_e_proximo_aparece(self):
        with patch.object(app,'agora_brasilia',return_value=app.fuso_br.localize(app.datetime(2026,11,4,12))):
            self.run_ok();self.ir_para('Palpitar')
            self.assertEqual(self.at.session_state['envio_gp'],'Brasil')
            self.gabaritos=pd.DataFrame([{'GP':'Brasil','Tipo':'Corrida Principal','P1':'Max Verstappen'}])
            self.run_ok()
            self.assertEqual(self.at.session_state['envio_gp'],'Las Vegas')
            self.assertTrue(any('GP de Las Vegas' in m.value for m in self.at.markdown if 'gp-fixo' in m.value))
            self.ir_para('Início')   # o cartão da próxima corrida agora fica na tela de Início
            cartao=next(m.value for m in self.at.markdown if '<section class="race-weekend"' in m.value)
            self.assertIn('GP de Las Vegas',cartao)
            self.assertNotIn('GP do Brasil',cartao)
            self.assertIn('22/11 <b>01:00</b>',cartao)

    def test_cartao_avanca_sem_participante_e_retorna_apos_reset(self):
        with patch.object(app,'agora_brasilia',return_value=app.fuso_br.localize(app.datetime(2026,11,4,12))):
            self.gabaritos=pd.DataFrame([{'GP':'Brasil','Tipo':'Corrida Principal'}])
            self.run_ok()
            self.assertEqual(self.at.radio(key='navegacao').value,'Início')
            self.assertTrue(any('race-weekend' in m.value and 'GP de Las Vegas' in m.value for m in self.at.markdown))
            self.gabaritos=pd.DataFrame()
            self.run_ok()
            self.assertTrue(any('race-weekend' in m.value and 'GP do Brasil' in m.value for m in self.at.markdown))

    def test_pagina_aberta_nao_envia_palpite_quando_prazo_vence(self):
        relogio=[app.fuso_br.localize(app.datetime(2026,11,7,14,58))]
        def agora(valor=None):return valor if valor is not None else relogio[0]
        with patch.object(app,'agora_brasilia',side_effect=agora),patch.object(app,'guardar_dados') as salvar,patch.object(app,'enviar_recibo_email') as email:
            self.run_ok();self.ir_para('Palpitar')
            botao=next(b for b in self.at.button if 'Gravar meus palpites' in b.label)
            relogio[0]=app.fuso_br.localize(app.datetime(2026,11,7,14,59))
            botao.click();self.run_ok()
            salvar.assert_not_called();email.assert_not_called()
            self.assertTrue(any('Palpites encerrados' in m.value for m in self.at.warning))

    def test_sem_prazos_abertos_nao_mostra_formulario(self):
        with patch.object(app,'agora_brasilia',return_value=app.fuso_br.localize(app.datetime(2026,12,7,12))),patch.object(app,'guardar_dados') as salvar:
            self.run_ok();self.ir_para('Palpitar')
            self.assertTrue(any('Nenhuma sessão com prazo aberto' in m.value for m in self.at.info))
            self.assertFalse(any('Gravar meus palpites' in b.label for b in self.at.button));salvar.assert_not_called()

    def test_classificacao_com_graficos(self):
        self.gabaritos = pd.DataFrame([{'GP':'Brasil','Tipo':'Corrida Principal',
            **dict.fromkeys(app.CAMPOS_PALPITE,''),'P1':'Max Verstappen'}])
        self.run_ok()
        self.ir_para('Classificação')
        numeros=next(m.value for m in self.at.markdown if m.value.startswith('<div class="stat-row"'))
        self.assertIn('Pontos do líder</small><strong>150</strong>',numeros)
        self.assertEqual(len(self.at.dataframe),1)          # Geral: detalhe dos palpiteiros
        self.at.radio(key='painel_classificacao').set_value('Equipes');self.run_ok()
        self.assertEqual(len(self.at.dataframe),1)          # Equipes: tabela das equipes
        self.assertIn('Equipe',self.at.dataframe[0].value.columns)



    def test_navegacao_dos_paineis_de_estatisticas(self):
        self.gabaritos = pd.DataFrame([{'GP':'Brasil','Tipo':t,
            **dict.fromkeys(app.CAMPOS_PALPITE,''),'P1':'Max Verstappen','Pole':'Max Verstappen'} for t in app.SESSOES[:2]])
        self.run_ok()
        self.ir_para('Classificação')
        self.assertEqual(self.at.radio(key='painel_classificacao').options,['Geral','Equipes','Título','Estratégia'])
        self.at.radio(key='painel_classificacao').set_value('Estratégia');self.run_ok()
        for extra in ['Raio-X do palpiteiro','Mapa de ultrapassagens','Evolução e calendário']:
            self.at.radio(key='painel_classificacao_mais').set_value(extra);self.run_ok()
        self.at.radio(key='painel_classificacao').set_value('Título');self.run_ok()
        self.at.slider[0].set_value(75);self.run_ok()
        for painel in ['Equipes','Geral']:
            self.at.radio(key='painel_classificacao').set_value(painel);self.run_ok()
        self.at.selectbox(key='filtro_classificacao').select('Brasil');self.run_ok()
        self.at.selectbox(key='filtro_classificacao').select('Abu Dhabi');self.run_ok()
        self.assertTrue(any('Ainda não há pontuação' in x.value for x in self.at.info))



    @patch.object(app, 'agora_brasilia', return_value=app.fuso_br.localize(app.datetime(2026, 11, 4, 12)))
    def test_envio_do_ryo_mantem_nome_original_no_csv(self, _relogio):
        self.run_ok()
        self.ir_para('Palpitar')
        campo=next(x for x in self.at.selectbox if x.label.startswith('Pole position'))
        self.assertIn('Ryo Hirakawa · Haas',campo.options)
        self.assertFalse(any('Esteban Ocon' in x for x in campo.options))
        campo.select_index(campo.options.index('Ryo Hirakawa · Haas'));self.run_ok()
        with patch.object(app,'guardar_dados',return_value=True) as salvar, \
             patch.object(app,'enviar_recibo_email',return_value=True):
            next(b for b in self.at.button if 'Gravar meus palpites' in b.label).click();self.run_ok()
            self.assertEqual(salvar.call_args.args[0]['Pole'],'Ryo Hirakawa')


    def test_mapa_interativo_com_pontos_individuais_e_restauracao(self):
        self.gabaritos=pd.DataFrame([{'GP':'Brasil','Tipo':t,**dict.fromkeys(app.CAMPOS_PALPITE,''),'Pole':'Max Verstappen','P1':'Max Verstappen'} for t in app.SESSOES[:2]])
        self.run_ok()
        self.abrir_mapa()
        self.at.selectbox(key='mapa_usuario').select('George Fleury');self.run_ok()
        next(s for s in self.at.slider if s.label=='Seus pontos nas sessões pendentes').set_value(400);self.run_ok()
        self.assertEqual(next(m for m in self.at.metric if m.label=='Posição neste cenário').value,'1º')
        next(c for c in self.at.checkbox if c.label=='Ativar ajustes individuais').set_value(True);self.run_ok()
        next(n for n in self.at.number_input if n.label=='Rodolfo Brandão').set_value(500);self.run_ok()
        self.assertEqual(next(m for m in self.at.metric if m.label=='Posição neste cenário').value,'2º')
        next(s for s in self.at.slider if s.label=='Seus pontos nas sessões pendentes').set_value(700);self.run_ok()
        self.assertEqual(next(m for m in self.at.metric if m.label=='Posição neste cenário').value,'1º')
        next(b for b in self.at.button if b.key=='mapa_restaurar').click();self.run_ok()
        self.assertEqual(len(self.at.number_input),0)
        self.assertFalse(next(c for c in self.at.checkbox if c.label=='Ativar ajustes individuais').value)

    def test_mapa_pontuacao_igual_atualiza_rivais_sem_gravar(self):
        self.gabaritos=pd.DataFrame([{'GP':'Brasil','Tipo':t,**dict.fromkeys(app.CAMPOS_PALPITE,''),'Pole':'Max Verstappen','P1':'Max Verstappen'} for t in app.SESSOES[:2]])
        self.run_ok()
        with patch.object(app,'guardar_dados') as salvar,patch.object(app,'enviar_recibo_email') as email:
            self.abrir_mapa()
            self.at.selectbox(key='mapa_usuario').select('George Fleury');self.run_ok()
            self.at.radio(key='mapa_base').set_value('Pontuação igual');self.run_ok()
            for pontos in (100,250):
                next(s for s in self.at.slider if s.label=='Pontuação inicial de cada adversário').set_value(pontos);self.run_ok()
                df=self.at.dataframe[-1].value
                self.assertEqual(df.set_index('Usuario').loc['Rodolfo Brandão','Pontos no GP'],pontos)
            salvar.assert_not_called();email.assert_not_called()



    def test_horarios_visiveis_na_tela_de_inicio(self):
        from datetime import datetime
        cartao=app.html_cartao_horarios(datetime(2026,11,3,14))
        with patch.object(app,'html_cartao_horarios',return_value=cartao):
            self.run_ok()
            self.assertEqual(self.at.radio(key='navegacao').value,'Início')
            self.assertTrue(any('GP do Brasil' in m.value and 'HORÁRIOS DAS SESSÕES' in m.value for m in self.at.markdown))


    def test_aba_formula1_publica_com_tres_paineis_e_fotos(self):
        from copy import deepcopy
        referencia=deepcopy(app.F1_BACKUP_2026)
        pacote={tipo:{'dados':referencia[tipo],'consultado_em':referencia['conferido_em'],'backup':False,'erro':None} for tipo in ('pilotos','equipes','resultado')}
        pacote['fotos']=referencia['fotos']
        self.run_ok()
        self.assertEqual(self.at.radio(key='navegacao').options,app.MENU_PRINCIPAL)
        with patch.object(app,'carregar_central_f1',return_value=pacote), \
             patch.object(app,'guardar_dados') as salvar,patch.object(app,'enviar_recibo_email') as email:
            self.at.radio(key='navegacao').set_value('Fórmula 1');self.run_ok()
            self.assertEqual(self.at.radio(key='f1_painel').value,'Central F1')   # a central abre primeiro
            self.at.radio(key='f1_painel').set_value('Pilotos');self.run_ok()
            self.assertTrue(self.at.checkbox(key='f1_automatico').value)
            self.assertTrue(any('f1-table' in m.value and 'Kimi Antonelli' in m.value and 'media.formula1.com' in m.value for m in self.at.markdown))
            self.at.text_input(key='f1_busca').set_value('Bortoleto');self.run_ok()
            df=self.at.dataframe[-1].value
            self.assertEqual(df.iloc[0]['Piloto'],'Gabriel Bortoleto')
            for painel in ['Construtores','Última corrida','Pilotos']:
                self.at.radio(key='f1_painel').set_value(painel);self.run_ok()
            self.at.checkbox(key='f1_automatico').set_value(False);self.run_ok()
            salvar.assert_not_called();email.assert_not_called()

    def test_gp_do_fim_de_semana_exibe_classificacao_e_sessao_futura(self):
        fixtures = {
            'meetings': [{'meeting_name':'São Paulo Grand Prix','meeting_key':1299,
                          'date_start':'2026-11-06T15:30:00+00:00'}],
            'sessions': [{'session_key':11408,'session_name':'Qualifying',
                          'date_start':'2026-11-07T18:00:00+00:00'},
                         {'session_key':11409,'session_name':'Race',
                          'date_start':'2026-11-08T17:00:00+00:00'}],
            'session_result': [{'position':1,'driver_number':1,'duration':[90.939,89.207,87.47],
                                'number_of_laps':24}],
            'drivers': [{'driver_number':1,'full_name':'Lando Norris','team_name':'McLaren'}],
        }
        agora = app.fuso_br.localize(app.datetime(2026, 11, 7, 17))
        with patch.object(app, 'agora_brasilia', return_value=agora), \
             patch.object(app, 'carregar_central_f1', return_value={
                 k:{'dados':None,'erro':'teste','backup':False}
                 for k in ('pilotos','equipes','resultado')}), \
             patch.object(app, 'consultar_sessoes_openf1', side_effect=lambda rota, *_: fixtures[rota]) as consultar:
            self.run_ok()
            self.at.radio(key='navegacao').set_value('Fórmula 1');self.run_ok()
            self.at.radio(key='f1_painel').set_value('Central F1');self.run_ok()
            self.assertIn('GP de São Paulo', self.at.selectbox(key='f1_gp_2026').options[0])
            tabela = self.at.dataframe[0].value
            self.assertEqual(tabela.iloc[0]['Piloto'], 'Lando Norris')
            self.assertEqual(tabela.iloc[0]['Q3'], '1:27.470')
            consultar.reset_mock()
            self.at.selectbox(key='f1_sessao_1299').select_index(1);self.run_ok()
            self.assertTrue(any('Sessão programada' in x.value for x in self.at.info))
            self.assertFalse(any(c.args[0] == 'session_result' for c in consultar.call_args_list))

    def test_gp_do_fim_de_semana_mostra_voltas_e_ritmo_por_pneu(self):
        fixtures = {
            'meetings': [{'meeting_name':'São Paulo Grand Prix','meeting_key':1299,'date_start':'2026-11-06T15:30:00+00:00'}],
            'sessions': [{'session_key':11409,'session_name':'Race','date_start':'2026-11-08T17:00:00+00:00'}],
            'session_result': [{'position':1,'driver_number':1,'duration':5400.0,'gap_to_leader':0,'number_of_laps':12}],
            'drivers': [{'driver_number':1,'full_name':'Lando Norris','team_name':'McLaren'}],
            'stints': [{'driver_number':1,'stint_number':1,'compound':'MEDIUM','lap_start':1,'lap_end':6,'tyre_age_at_start':0},
                       {'driver_number':1,'stint_number':2,'compound':'HARD','lap_start':7,'lap_end':None,'tyre_age_at_start':0}],
            'laps': [{'driver_number':1,'lap_number':n,'lap_duration':90+0.1*n,'is_pit_out_lap':n == 7} for n in range(1, 13)],
        }
        agora = app.fuso_br.localize(app.datetime(2026, 11, 9, 12))
        with patch.object(app, 'agora_brasilia', return_value=agora), \
             patch.object(app, 'carregar_central_f1', return_value={
                 k:{'dados':None,'erro':'teste','backup':False} for k in ('pilotos','equipes','resultado')}), \
             patch.object(app, 'consultar_sessoes_openf1', side_effect=lambda rota, *_: fixtures[rota]):
            self.run_ok()
            self.at.radio(key='navegacao').set_value('Fórmula 1');self.run_ok()
            self.at.radio(key='f1_painel').set_value('Central F1');self.run_ok()
            principal, desempenho = self.at.dataframe[0].value, self.at.dataframe[1].value
            self.assertEqual(principal.iloc[0]['Pneus usados (voltas)'], '🟡 Médio 6 · ⚪ Duro 6')
            self.assertEqual(desempenho['Pneu'].tolist(), ['🟡 Médio', '⚪ Duro'])
            self.assertEqual(desempenho['Voltas'].tolist(), [6, 6])

    def test_gp_do_fim_de_semana_continua_sem_tempos_de_volta(self):
        fixtures = {
            'meetings': [{'meeting_name':'São Paulo Grand Prix','meeting_key':1299,'date_start':'2026-11-06T15:30:00+00:00'}],
            'sessions': [{'session_key':11409,'session_name':'Race','date_start':'2026-11-08T17:00:00+00:00'}],
            'session_result': [{'position':1,'driver_number':1,'duration':5400.0,'number_of_laps':12}],
            'drivers': [{'driver_number':1,'full_name':'Lando Norris','team_name':'McLaren'}],
            'stints': [{'driver_number':1,'stint_number':1,'compound':'SOFT','lap_start':1,'lap_end':12,'tyre_age_at_start':0}],
        }   # sem 'laps': o resultado e a contagem de voltas por pneu devem continuar aparecendo
        agora = app.fuso_br.localize(app.datetime(2026, 11, 9, 12))
        with patch.object(app, 'agora_brasilia', return_value=agora), \
             patch.object(app, 'carregar_central_f1', return_value={
                 k:{'dados':None,'erro':'teste','backup':False} for k in ('pilotos','equipes','resultado')}), \
             patch.object(app, 'consultar_sessoes_openf1', side_effect=lambda rota, *_: fixtures[rota]):
            self.run_ok()
            self.at.radio(key='navegacao').set_value('Fórmula 1');self.run_ok()
            self.at.radio(key='f1_painel').set_value('Central F1');self.run_ok()
            self.assertEqual(self.at.dataframe[0].value.iloc[0]['Pneus usados (voltas)'], '🔴 Macio 12')
            self.assertTrue(any('Tempos de volta indisponíveis' in c.value for c in self.at.caption))

    def test_formula1_continua_disponivel_sem_token_do_bolao(self):
        from copy import deepcopy
        referencia=deepcopy(app.F1_BACKUP_2026)
        pacote={tipo:{'dados':referencia[tipo],'consultado_em':referencia['conferido_em'],'backup':True,'erro':'offline'} for tipo in ('pilotos','equipes','resultado')}
        pacote['fotos']={}
        with patch.object(app,'GITHUB_TOKEN',None),patch.object(app,'carregar_central_f1',return_value=pacote):
            self.run_ok()
            self.at.radio(key='navegacao').set_value('Fórmula 1');self.run_ok()
            self.at.radio(key='f1_painel').set_value('Pilotos');self.run_ok()
            self.assertFalse(any('GITHUB_TOKEN' in e.value for e in self.at.error))
            self.assertTrue(any('cópia de referência' in e.value for e in self.at.warning))


class PneusF1Test(unittest.TestCase):
    """Voltas e ritmo por pneu na aba GP do fim de semana (dados sintéticos do OpenF1)."""
    def dados(self):
        stints = [
            {'driver_number': 1, 'stint_number': 1, 'compound': 'MEDIUM', 'lap_start': 1, 'lap_end': 10, 'tyre_age_at_start': 0},
            {'driver_number': 1, 'stint_number': 2, 'compound': 'HARD', 'lap_start': 11, 'lap_end': None, 'tyre_age_at_start': 0},
            {'driver_number': 4, 'stint_number': 1, 'compound': 'SOFT', 'lap_start': 1, 'lap_end': 5, 'tyre_age_at_start': 0},
            {'driver_number': 4, 'stint_number': 2, 'compound': 'MEDIUM', 'lap_start': 6, 'lap_end': 20, 'tyre_age_at_start': 2},
        ]
        voltas = [{'driver_number': 1, 'lap_number': n, 'is_pit_out_lap': n == 11,
                   'lap_duration': 90 + 0.1 * (n - 11 if n > 10 else n)} for n in range(1, 31)]
        voltas[4]['lap_duration'] = 140.0   # volta de safety car
        voltas += [{'driver_number': 4, 'lap_number': n, 'lap_duration': 91.0, 'is_pit_out_lap': n == 6}
                   for n in range(1, 21)]
        pilotos = [{'driver_number': 1, 'full_name': 'Lando Norris'}, {'driver_number': 4, 'full_name': 'Oscar Piastri'}]
        return stints, voltas, pilotos

    def test_contagem_de_voltas_por_pneu_com_trecho_em_andamento(self):
        stints, voltas, _ = self.dados()
        r = f1_dados.resumo_pneus_voltas_f1(f1_dados.voltas_por_pneu_f1(stints, voltas))
        self.assertEqual(r['1'], '🟡 Médio 10 · ⚪ Duro 20')
        self.assertEqual(r['4'], '🔴 Macio 5 · 🟡 Médio 15')

    def test_ultimo_trecho_sem_fim_usa_voltas_do_resultado_sem_tabela_de_voltas(self):
        stints, _, _ = self.dados()
        r = f1_dados.resumo_pneus_voltas_f1(f1_dados.voltas_por_pneu_f1(stints, [], {1: 30, 4: 20}))
        self.assertEqual(r['1'], '🟡 Médio 10 · ⚪ Duro 20')

    def test_ritmo_ignora_volta_1_box_e_safety_car(self):
        stints, voltas, pilotos = self.dados()
        t = f1_dados.tabela_desempenho_pneus_f1(f1_dados.voltas_por_pneu_f1(stints, voltas), pilotos).set_index(['Nº', 'Pneu'])
        self.assertEqual(t.loc[('1', '🟡 Médio'), 'Voltas'], 10)
        self.assertEqual(t.loc[('1', '🟡 Médio'), 'Voltas válidas'], 7)   # -volta 1, -chegada ao box, -safety car
        self.assertEqual(t.loc[('4', '🟡 Médio'), 'Melhor volta'], '1:31.000')

    def test_degradacao_so_com_voltas_suficientes_e_so_em_corrida(self):
        stints, voltas, pilotos = self.dados()
        vp = f1_dados.voltas_por_pneu_f1(stints, voltas)
        t = f1_dados.tabela_desempenho_pneus_f1(vp, pilotos).set_index(['Nº', 'Pneu'])
        self.assertEqual(t.loc[('1', '⚪ Duro'), 'Degradação (s/volta)'], '+0.100')
        self.assertEqual(t.loc[('4', '🔴 Macio'), 'Degradação (s/volta)'], '—')   # só 3 voltas válidas
        sem = f1_dados.tabela_desempenho_pneus_f1(vp, pilotos, com_degradacao=False)
        self.assertTrue((sem['Degradação (s/volta)'] == '—').all())

    def test_ordem_segue_a_classificacao(self):
        stints, voltas, pilotos = self.dados()
        t = f1_dados.tabela_desempenho_pneus_f1(f1_dados.voltas_por_pneu_f1(stints, voltas), pilotos, True, [4, 1])
        self.assertEqual(t['Nº'].drop_duplicates().tolist(), ['4', '1'])

    def test_entradas_vazias_ou_incompletas_nao_quebram(self):
        vazio = f1_dados.voltas_por_pneu_f1([], [])
        self.assertTrue(vazio.empty)
        self.assertEqual(f1_dados.resumo_pneus_voltas_f1(vazio), {})
        self.assertTrue(f1_dados.tabela_desempenho_pneus_f1(vazio, []).empty)
        ruins = [{'driver_number': None, 'lap_start': 1}, {'driver_number': 1, 'lap_start': None},
                 {'driver_number': 1, 'stint_number': 1, 'compound': None, 'lap_start': 1, 'lap_end': 2}]
        r = f1_dados.voltas_por_pneu_f1(ruins, [{'driver_number': 1, 'lap_number': 2, 'lap_duration': None}])
        self.assertEqual(r['Pneu'].tolist(), ['Não informado'] * 2)

    def test_coluna_da_tabela_da_sessao_mostra_voltas(self):
        stints, voltas, pilotos = self.dados()
        pneus = f1_dados.tabela_pneus_f1(stints, pilotos)
        resumo = f1_dados.resumo_pneus_voltas_f1(f1_dados.voltas_por_pneu_f1(stints, voltas))
        res = [{'position': 1, 'driver_number': 1, 'number_of_laps': 30}]
        t = f1_dados.tabela_sessao_openf1(res, pilotos, 'Race', pneus, resumo)
        self.assertEqual(t.iloc[0]['Pneus usados (voltas)'], '🟡 Médio 10 · ⚪ Duro 20')
        sem = f1_dados.tabela_sessao_openf1(res, pilotos, 'Race', pneus)
        self.assertEqual(sem.iloc[0]['Pneus usados (voltas)'], '🟡 Médio · ⚪ Duro')


class WhatsAppLembreteTest(unittest.TestCase):
    """Lembretes por WhatsApp (Cloud API da Meta): rede e GitHub simulados."""
    ADMIN = '5562988887777'

    def setUp(self):
        lembretes.vincular(vars(app))
        self.agora = app.fuso_br.localize(app.datetime(2026, 12, 6, 9, 50))   # Abu Dhabi: fecha 09:59
        self.livro = pd.DataFrame()
        self.gabaritos = pd.DataFrame()
        self.palpites = pd.DataFrame([{'Usuario': 'George Fleury', 'GP': 'Abu Dhabi', 'Tipo': 'Corrida Principal'}])
        self.enviados = []
        def ler(arquivo):
            if arquivo == app.ARQUIVO_DADOS: return self.palpites.copy(), 'sha'
            if arquivo == app.ARQUIVO_GABARITOS: return self.gabaritos.copy(), 'sha'
            return self.livro.copy(), 'sha'
        def escrever(arquivo, df, sha, mensagem):
            self.livro = df.copy(); return True
        def enviar(telefone, parametros):
            self.enviados.append((telefone, parametros)); return self.retorno
        self.retorno = ('Aceito', '')
        self.patches = [
            patch.object(app, 'agora_brasilia', return_value=self.agora),
            patch.object(app, 'WHATSAPP_TOKEN', 'token-secreto-de-teste'),
            patch.object(app, 'WHATSAPP_PHONE_ID', '123456'),
            patch.object(app, 'WHATSAPP_NUMERO_ADMIN', self.ADMIN),
            patch.object(app, '_ler_dados_remotos', side_effect=ler),
            patch.object(app, '_escrever_csv', side_effect=escrever),
            patch.object(lembretes, '_enviar_whatsapp_modelo', side_effect=enviar),
        ]
        for p in self.patches: p.start()

    def tearDown(self):
        for p in reversed(self.patches): p.stop()

    def test_normalizacao_de_telefone(self):
        n = lembretes.normalizar_telefone_whatsapp
        self.assertEqual(n('(62) 99999-1234'), '5562999991234')
        self.assertEqual(n('+55 62 99999-1234'), '5562999991234')
        self.assertEqual(n('62 3333-1234'), '556233331234')
        for ruim in ('', None, '123', 'abc', '1' * 20): self.assertIsNone(n(ruim))

    def test_modo_teste_envia_somente_ao_administrador_e_limita(self):
        r = lembretes.enviar_lembretes_whatsapp('Abu Dhabi', 'Corrida Principal')
        self.assertIsNone(r['erro'])
        self.assertEqual(r['aceitos'], lembretes.LIMITE_TESTE_WHATSAPP)
        self.assertEqual(r['limitados'], 19 - lembretes.LIMITE_TESTE_WHATSAPP)   # 20 participantes, 1 já palpitou
        self.assertEqual({t for t, _ in self.enviados}, {self.ADMIN})
        self.assertTrue(all(p[0].startswith('[TESTE] ') for _, p in self.enviados))
        self.assertNotIn('George Fleury', [p[0].removeprefix('[TESTE] ') for _, p in self.enviados])
        self.assertEqual(set(self.livro['Estado']), {'Aceito'})
        self.assertEqual(set(self.livro['Telefone_final']), {'7777'})
        self.assertNotIn(self.ADMIN, self.livro.to_csv())   # só os 4 últimos dígitos vão ao repositório

    def test_segundo_envio_nao_duplica_aceitos_mas_recusados_podem_repetir(self):
        lembretes.enviar_lembretes_whatsapp('Abu Dhabi', 'Corrida Principal')
        r = lembretes.enviar_lembretes_whatsapp('Abu Dhabi', 'Corrida Principal')
        self.assertEqual((r['aceitos'], r['ignorados']), (0, lembretes.LIMITE_TESTE_WHATSAPP))
        self.livro['Estado'] = 'Recusado'
        self.enviados.clear()
        r = lembretes.enviar_lembretes_whatsapp('Abu Dhabi', 'Corrida Principal')
        self.assertEqual(r['aceitos'], lembretes.LIMITE_TESTE_WHATSAPP)

    def test_falha_incerta_bloqueia_reenvio_e_recusa_mostra_detalhe(self):
        self.retorno = ('Verificar', 'tempo esgotado')
        r = lembretes.enviar_lembretes_whatsapp('Abu Dhabi', 'Corrida Principal')
        self.assertEqual(r['verificar'], lembretes.LIMITE_TESTE_WHATSAPP)
        self.assertTrue(r['detalhes'])
        self.enviados.clear()
        r = lembretes.enviar_lembretes_whatsapp('Abu Dhabi', 'Corrida Principal')
        self.assertEqual((len(self.enviados), r['ignorados']), (0, lembretes.LIMITE_TESTE_WHATSAPP))

    def test_participantes_destravado_usa_telefone_de_cada_um_e_so_a_15_minutos(self):
        fones = {'Rodolfo Brandão': '(62) 98888-5678', 'Myke Ribeiro': '62999991234'}
        with patch.object(app, 'BLOQUEAR_WHATSAPP_PALPITEIROS', False), \
             patch.object(lembretes, '_telefones_whatsapp', return_value=fones):
            prazo, tarefas, sem = lembretes.preparar_lembretes_whatsapp(self.palpites, self.gabaritos, 'Abu Dhabi', 'Corrida Principal')
            self.assertEqual({t['Usuario']: t['Telefone'] for t in tarefas},
                             {'Rodolfo Brandão': '5562988885678', 'Myke Ribeiro': '5562999991234'})
            self.assertEqual(len(sem), 17)
            with patch.object(app, 'agora_brasilia', return_value=self.agora - app.timedelta(minutes=20)):
                r = lembretes.enviar_lembretes_whatsapp('Abu Dhabi', 'Corrida Principal')
                self.assertIn('15 minutos', r['erro']); self.assertEqual(self.enviados, [])
            r = lembretes.enviar_lembretes_whatsapp('Abu Dhabi', 'Corrida Principal')
            self.assertEqual(r['aceitos'], 2)
            self.assertEqual({t for t, _ in self.enviados}, {'5562988885678', '5562999991234'})
            self.assertFalse(any(p[0].startswith('[TESTE]') for _, p in self.enviados))

    def test_sessao_fechada_ou_sem_configuracao_nao_envia(self):
        with patch.object(app, 'agora_brasilia', return_value=self.agora + app.timedelta(minutes=10)):
            r = lembretes.enviar_lembretes_whatsapp('Abu Dhabi', 'Corrida Principal')
            self.assertIn('encerrados', r['erro']); self.assertEqual(self.enviados, [])
        with patch.object(app, 'WHATSAPP_TOKEN', None):
            r = lembretes.enviar_lembretes_whatsapp('Abu Dhabi', 'Corrida Principal')
            self.assertIn('WHATSAPP_TOKEN', r['erro']); self.assertEqual(self.enviados, [])


class WhatsAppEnvioHttpTest(unittest.TestCase):
    """Formato da chamada à Cloud API e tratamento de respostas (urlopen simulado)."""
    def setUp(self):
        lembretes.vincular(vars(app))
        self.p = [patch.object(app, 'WHATSAPP_TOKEN', 'token-secreto-de-teste'),
                  patch.object(app, 'WHATSAPP_PHONE_ID', '123456'),
                  patch.object(app, 'WHATSAPP_API_VERSAO', 'v23.0'),
                  patch.object(app, 'WHATSAPP_MODELO', 'lembrete_palpite'),
                  patch.object(app, 'WHATSAPP_IDIOMA', 'pt_BR')]
        for x in self.p: x.start()

    def tearDown(self):
        for x in reversed(self.p): x.stop()

    def resposta(self, corpo):
        r = MagicMock(); r.read.return_value = json.dumps(corpo).encode()
        r.__enter__.return_value = r; return r

    def test_requisicao_no_formato_da_meta(self):
        with patch.object(app.urllib.request, 'urlopen', return_value=self.resposta({'messages': [{'id': 'wamid.X'}]})) as u:
            estado, _ = lembretes._enviar_whatsapp_modelo('(62) 99999-1234', ['Fulano\nSicrano', 'Abu Dhabi (Corrida)', '06/12 às 09:59', 'https://x.test/'])
        self.assertEqual(estado, 'Aceito')
        req = u.call_args.args[0]
        self.assertEqual(req.full_url, 'https://graph.facebook.com/v23.0/123456/messages')
        self.assertEqual(req.get_header('Authorization'), 'Bearer token-secreto-de-teste')
        corpo = json.loads(req.data)
        self.assertEqual((corpo['messaging_product'], corpo['to'], corpo['type']), ('whatsapp', '+5562999991234', 'template'))
        self.assertEqual(corpo['template']['name'], 'lembrete_palpite')
        self.assertEqual(corpo['template']['language'], {'code': 'pt_BR'})
        textos = [p['text'] for p in corpo['template']['components'][0]['parameters']]
        self.assertEqual(textos[0], 'Fulano Sicrano')   # sem quebra de linha
        self.assertEqual(len(textos), 4)

    def test_hello_world_nao_envia_variaveis(self):
        with patch.object(app, 'WHATSAPP_MODELO', 'hello_world'), patch.object(app, 'WHATSAPP_IDIOMA', 'en_US'), \
             patch.object(app.urllib.request, 'urlopen', return_value=self.resposta({'messages': [{'id': 'a'}]})) as u:
            self.assertEqual(lembretes._enviar_whatsapp_modelo('5562999991234', ['x'])[0], 'Aceito')
        self.assertNotIn('components', json.loads(u.call_args.args[0].data)['template'])

    def test_erro_4xx_recusado_com_codigo_da_meta_sem_vazar_token(self):
        erro = app.urllib.error.HTTPError('u', 400, 'Bad', {}, io.BytesIO(json.dumps(
            {'error': {'code': 131030, 'message': 'Recipient phone number not in allowed list'}}).encode()))
        with patch.object(app.urllib.request, 'urlopen', side_effect=erro):
            estado, detalhe = lembretes._enviar_whatsapp_modelo('5562999991234', ['a'] * 4)
        self.assertEqual(estado, 'Recusado')
        self.assertIn('131030', detalhe)
        self.assertNotIn('token-secreto-de-teste', detalhe)

    def test_5xx_timeout_e_resposta_sem_id_ficam_para_conferencia(self):
        e500 = app.urllib.error.HTTPError('u', 503, 'x', {}, io.BytesIO(b'{}'))
        for efeito in (e500, TimeoutError('lento'), app.urllib.error.URLError('rede')):
            with patch.object(app.urllib.request, 'urlopen', side_effect=efeito):
                self.assertEqual(lembretes._enviar_whatsapp_modelo('5562999991234', ['a'] * 4)[0], 'Verificar')
        with patch.object(app.urllib.request, 'urlopen', return_value=self.resposta({'ok': True})):
            self.assertEqual(lembretes._enviar_whatsapp_modelo('5562999991234', ['a'] * 4)[0], 'Verificar')

    def test_sem_configuracao_ou_numero_invalido_nao_chama_a_rede(self):
        with patch.object(app.urllib.request, 'urlopen') as u:
            self.assertEqual(lembretes._enviar_whatsapp_modelo('123', ['a'])[0], 'Recusado')
            with patch.object(app, 'WHATSAPP_TOKEN', None):
                self.assertEqual(lembretes._enviar_whatsapp_modelo('5562999991234', ['a'])[0], 'Recusado')
            u.assert_not_called()

    def test_telefones_em_json_invalido_viram_vazio(self):
        with patch.object(app, 'configuracao', side_effect=lambda n, p=None: '{quebrado'):
            self.assertEqual(lembretes._telefones_whatsapp(), {})
        with patch.object(app, 'configuracao', side_effect=lambda n, p=None: '{"Ana": "62999991234"}'):
            self.assertEqual(lembretes._telefones_whatsapp(), {'Ana': '62999991234'})


class MensagemGrupoWhatsAppTest(unittest.TestCase):
    """Mensagem pronta para colar no grupo: texto, link do WhatsApp e painel (st simulado)."""
    def setUp(self):
        lembretes.vincular(vars(app))
        self.limite = app.fuso_br.localize(app.datetime(2026, 12, 6, 9, 59))   # Abu Dhabi, domingo
        self.cedo = app.fuso_br.localize(app.datetime(2026, 12, 5, 20, 0))

    def test_pendentes_ignora_quem_palpitou_na_sessao_mas_nao_em_outra(self):
        palpites = pd.DataFrame([
            {'Usuario': 'George Fleury', 'GP': 'Abu Dhabi', 'Tipo': 'Corrida Principal'},
            {'Usuario': 'Myke Ribeiro', 'GP': 'Abu Dhabi', 'Tipo': 'Classificação Principal (Pole)'},
            {'Usuario': 'Rodolfo Brandão', 'GP': 'Catar', 'Tipo': 'Corrida Principal'}])
        r = lembretes.palpiteiros_pendentes(palpites, 'Abu Dhabi', 'Corrida Principal')
        self.assertNotIn('George Fleury', r)
        self.assertIn('Myke Ribeiro', r); self.assertIn('Rodolfo Brandão', r)
        self.assertEqual(len(r), len(app.participantes) - 1)
        self.assertEqual(lembretes.palpiteiros_pendentes(pd.DataFrame(), 'Abu Dhabi', 'Corrida Principal'), list(app.participantes))

    def test_mensagem_normal(self):
        m = lembretes.montar_mensagem_grupo_whatsapp('Abu Dhabi', 'Corrida Principal', self.limite, ['Ana', 'Beto'], self.cedo)
        self.assertTrue(m.startswith('🏁 *Bolão F1*'))
        self.assertIn('*GP de Abu Dhabi · Corrida Principal*', m)
        self.assertIn('domingo (06/12) às 09:59 (Brasília)', m)
        self.assertIn('• Ana\n• Beto', m)
        self.assertTrue(m.rstrip().endswith(app.URL_PLATAFORMA))

    def test_mensagem_de_ultimos_minutos_e_sem_pendentes(self):
        m = lembretes.montar_mensagem_grupo_whatsapp('Abu Dhabi', 'Corrida Principal', self.limite, ['Ana'], self.limite - app.timedelta(minutes=20))
        self.assertTrue(m.startswith('⚠️ *ÚLTIMOS MINUTOS!*'))
        self.assertIsNone(lembretes.montar_mensagem_grupo_whatsapp('Abu Dhabi', 'Corrida Principal', self.limite, [], self.cedo))

    def test_link_do_whatsapp_preserva_o_texto(self):
        from urllib.parse import unquote
        m = lembretes.montar_mensagem_grupo_whatsapp('Abu Dhabi', 'Corrida Principal', self.limite, ['José & Maria'], self.cedo)
        link = lembretes.link_whatsapp_texto(m)
        self.assertTrue(link.startswith('https://wa.me/?text='))
        self.assertNotIn('\n', link); self.assertNotIn(' ', link); self.assertNotIn('(', link)
        self.assertEqual(unquote(link.removeprefix('https://wa.me/?text=')), m)

    def test_painel_mostra_mensagem_e_link_com_streamlit_simulado(self):
        st = MagicMock()
        st.selectbox.side_effect = lambda rotulo, opcoes, **k: opcoes[0]
        palpites = pd.DataFrame([{'Usuario': 'George Fleury', 'GP': 'Abu Dhabi', 'Tipo': 'Corrida Principal'}])
        agora = app.fuso_br.localize(app.datetime(2026, 12, 5, 20, 0))
        def ler(arquivo): return (palpites if arquivo == app.ARQUIVO_DADOS else pd.DataFrame()), 'sha'
        with patch.object(lembretes_telas, 'st', st), patch.object(app, 'ler_dados', side_effect=ler), \
             patch.object(app, 'agora_brasilia', return_value=agora), \
             patch.object(app, 'gps_disponiveis_palpite', return_value=['Abu Dhabi']), \
             patch.object(app, 'sessoes_disponiveis', return_value=['Corrida Principal']):
            lembretes_telas.admin_lembretes_grupo_whatsapp()
        texto = st.code.call_args.args[0]
        self.assertIn('Ainda não palpitaram:', texto)
        self.assertNotIn('George Fleury', texto)
        self.assertTrue(any('https://wa.me/?text=' in c.args[0] for c in st.markdown.call_args_list))
        st.error.assert_not_called()

    def test_mensagem_individual_e_link_do_contato(self):
        from urllib.parse import unquote
        m = lembretes.mensagem_individual_whatsapp('Delvânia Belo', 'Abu Dhabi', 'Corrida Principal', self.limite, self.cedo)
        self.assertTrue(m.startswith('Olá, Delvânia! 🏁'))
        self.assertIn('*GP de Abu Dhabi · Corrida Principal*', m)
        self.assertIn('domingo (06/12) às 09:59', m)
        u = lembretes.mensagem_individual_whatsapp('Delvânia Belo', 'Abu Dhabi', 'Corrida Principal', self.limite, self.limite - app.timedelta(minutes=10))
        self.assertTrue(u.startswith('⚠️ Delvânia, últimos minutos!'))
        link = lembretes.link_whatsapp_contato('(62) 99999-1234', m)
        self.assertTrue(link.startswith('https://wa.me/5562999991234?text='))
        self.assertNotIn(' ', link); self.assertNotIn('\n', link)
        self.assertEqual(unquote(link.split('?text=', 1)[1]), m)
        for ruim in (None, '', '123'): self.assertIsNone(lembretes.link_whatsapp_contato(ruim, m))

    def test_painel_cria_botao_so_para_pendentes_com_telefone(self):
        st = MagicMock()
        st.selectbox.side_effect = lambda rotulo, opcoes, **k: opcoes[0]
        palpites = pd.DataFrame([{'Usuario': 'George Fleury', 'GP': 'Abu Dhabi', 'Tipo': 'Corrida Principal'}])
        agora = app.fuso_br.localize(app.datetime(2026, 12, 6, 9, 50))
        fones = {'George Fleury': '62911110000', 'Myke Ribeiro': '(62) 99999-1234', 'Fulano Inexistente': '62900000000'}
        def ler(arquivo): return (palpites if arquivo == app.ARQUIVO_DADOS else pd.DataFrame()), 'sha'
        with patch.object(lembretes_telas, 'st', st), patch.object(app, 'ler_dados', side_effect=ler), \
             patch.object(app, 'agora_brasilia', return_value=agora), \
             patch.object(lembretes_telas, '_telefones_whatsapp', return_value=fones), \
             patch.object(app, 'gps_disponiveis_palpite', return_value=['Abu Dhabi']), \
             patch.object(app, 'sessoes_disponiveis', return_value=['Corrida Principal']):
            lembretes_telas.admin_lembretes_grupo_whatsapp()
        botoes = [c.args[0] for c in st.markdown.call_args_list if 'Avisar no WhatsApp' in c.args[0]]
        self.assertEqual(len(botoes), 1)                      # só Myke: George já palpitou, os demais sem telefone
        self.assertIn('Myke Ribeiro', botoes[0]); self.assertIn('wa.me/5562999991234', botoes[0])
        avisos = ' '.join(c.args[0] for c in st.warning.call_args_list)
        self.assertIn('Sem telefone válido', avisos); self.assertIn('Fulano Inexistente', avisos)

    def test_painel_sem_telefones_orienta_a_cadastrar(self):
        st = MagicMock()
        st.selectbox.side_effect = lambda rotulo, opcoes, **k: opcoes[0]
        agora = app.fuso_br.localize(app.datetime(2026, 12, 5, 20, 0))
        with patch.object(lembretes_telas, 'st', st), patch.object(app, 'ler_dados', return_value=(pd.DataFrame(), 'sha')), \
             patch.object(app, 'agora_brasilia', return_value=agora), patch.object(lembretes_telas, '_telefones_whatsapp', return_value={}), \
             patch.object(app, 'gps_disponiveis_palpite', return_value=['Abu Dhabi']), \
             patch.object(app, 'sessoes_disponiveis', return_value=['Corrida Principal']):
            lembretes_telas.admin_lembretes_grupo_whatsapp()
        self.assertTrue(any('TELEFONES_WHATSAPP' in c.args[0] for c in st.info.call_args_list))
        st.error.assert_not_called()

    def test_painel_avisa_quando_todos_palpitaram(self):
        st = MagicMock()
        st.selectbox.side_effect = lambda rotulo, opcoes, **k: opcoes[0]
        todos = pd.DataFrame([{'Usuario': p, 'GP': 'Abu Dhabi', 'Tipo': 'Corrida Principal'} for p in app.participantes])
        agora = app.fuso_br.localize(app.datetime(2026, 12, 5, 20, 0))
        def ler(arquivo): return (todos if arquivo == app.ARQUIVO_DADOS else pd.DataFrame()), 'sha'
        with patch.object(lembretes_telas, 'st', st), patch.object(app, 'ler_dados', side_effect=ler), \
             patch.object(app, 'agora_brasilia', return_value=agora), \
             patch.object(app, 'gps_disponiveis_palpite', return_value=['Abu Dhabi']), \
             patch.object(app, 'sessoes_disponiveis', return_value=['Corrida Principal']):
            lembretes_telas.admin_lembretes_grupo_whatsapp()
        st.success.assert_called_once(); st.code.assert_not_called()


class _DadosFalsosF1:
    """Dados sintéticos no formato do OpenF1 (3 pilotos, 6 voltas) compartilhados pelos testes da central."""
    BASE = f1_dados.datetime(2026, 11, 8, 17, 0, 0, tzinfo=f1_dados.pytz.UTC)

    def iso(self, segundos):
        return (self.BASE + timedelta(seconds=segundos)).strftime('%Y-%m-%dT%H:%M:%S.%f+00:00')

    def setUp(self):
        self.pilotos = [
            {'driver_number': 1, 'name_acronym': 'NOR', 'full_name': 'Lando Norris', 'team_name': 'McLaren', 'team_colour': 'FF8000', 'headshot_url': 'https://x.test/nor.png'},
            {'driver_number': 81, 'name_acronym': 'PIA', 'full_name': 'Oscar Piastri', 'team_name': 'McLaren', 'team_colour': 'FF8000', 'headshot_url': None},
            {'driver_number': 44, 'name_acronym': 'HAM', 'full_name': 'Lewis Hamilton', 'team_name': 'Ferrari', 'team_colour': 'E80020', 'headshot_url': None}]
        self.mapa = f1_dados.mapa_pilotos_f1(self.pilotos)
        tempos = {1: [95.0, 90.2, 90.0, 90.4, 140.0, 90.1], 81: [96.0, 90.6, 90.5, 91.0, 140.0, 90.8], 44: [97.0, 91.0, 91.2, 91.5, 140.0, 91.1]}
        self.voltas = []
        for n, ts in tempos.items():
            inicio = 0.0
            for i, d in enumerate(ts, 1):
                self.voltas.append({'driver_number': n, 'lap_number': i, 'date_start': self.iso(inicio), 'lap_duration': d,
                                    'duration_sector_1': round(d * .3, 3), 'duration_sector_2': round(d * .4, 3), 'duration_sector_3': round(d * .3, 3),
                                    'i1_speed': 300 + n % 7, 'i2_speed': 280, 'st_speed': 320 + (n % 10), 'is_pit_out_lap': i == 5})
                inicio += d
        self.posicoes = [{'driver_number': 1, 'date': self.iso(0), 'position': 1}, {'driver_number': 81, 'date': self.iso(0), 'position': 2},
                         {'driver_number': 44, 'date': self.iso(0), 'position': 3},
                         {'driver_number': 81, 'date': self.iso(200), 'position': 1}, {'driver_number': 1, 'date': self.iso(200), 'position': 2}]

    def telemetria_falsa(self, vmax, duracao=10):
        car = [{'date': self.iso(0.27 * i), 'speed': vmax, 'throttle': 100, 'brake': 0, 'n_gear': 7, 'rpm': 11000, 'drs': 12} for i in range(int(duracao / .27))]
        loc = [{'date': self.iso(0.27 * i), 'x': 1000 * np.cos(i / 6), 'y': 600 * np.sin(i / 6), 'z': 0} for i in range(int(duracao / .27))]
        return f1_dados.preparar_telemetria_f1(car, loc, self.iso(0))


class CentralOpenF1DadosTest(_DadosFalsosF1, unittest.TestCase):
    """Lógica da central OpenF1 (f1_dados): não depende do Streamlit."""

    def test_url_codifica_mais_do_fuso_e_mantem_operadores(self):
        url = f1_dados._url_openf1('car_data', [('session_key', '=', 9), ('driver_number', '=', 1), ('date', '>=', '2026-11-08T17:00:00.123456+00:00')])
        self.assertEqual(url, 'https://api.openf1.org/v1/car_data?session_key=9&driver_number=1&date>=2026-11-08T17:00:00.123456%2B00:00')

    def test_limitador_respeita_30_por_minuto_e_avisa_quando_a_espera_e_longa(self):
        relogio = {'t': 0.0}
        controle = {'lock': f1_dados.RLock(), 'instantes': f1_dados.deque()}
        esperas = []
        def dormir(s):
            esperas.append(s); relogio['t'] += s
        for _ in range(f1_dados.OPENF1_MAX_POR_MINUTO):
            f1_dados._aguardar_vaga_openf1(controle, lambda: relogio['t'], dormir)
        self.assertLess(relogio['t'], 15)                       # 28 consultas cabem em poucos segundos (3/s)
        self.assertTrue(all(e >= 0 for e in esperas))
        relogio['t'] += 1
        with self.assertRaises(f1_dados.LimiteOpenF1):               # a 29ª precisaria esperar quase 1 minuto
            f1_dados._aguardar_vaga_openf1(controle, lambda: relogio['t'], dormir)
        relogio['t'] += 61                                      # passado 1 minuto, libera de novo
        f1_dados._aguardar_vaga_openf1(controle, lambda: relogio['t'], dormir)
        self.assertTrue(issubclass(f1_dados.LimiteOpenF1, OSError))

    def test_busca_trata_404_resposta_ruim_e_resposta_gigante(self):
        def resposta(corpo):
            r = MagicMock(); r.read.side_effect = lambda n=-1: corpo[:n] if n and n > 0 else corpo; r.__enter__.return_value = r; return r
        with patch.object(f1_dados, '_aguardar_vaga_openf1'):
            with patch.object(f1_dados.urllib.request, 'urlopen', side_effect=f1_dados.urllib.error.HTTPError('u', 404, 'nf', {}, io.BytesIO(b'{}'))):
                self.assertEqual(f1_dados._buscar_openf1('laps', [('session_key', '=', 1)]), [])
            with patch.object(f1_dados.urllib.request, 'urlopen', side_effect=f1_dados.urllib.error.HTTPError('u', 500, 'x', {}, io.BytesIO(b'{}'))):
                with self.assertRaises(f1_dados.urllib.error.HTTPError): f1_dados._buscar_openf1('laps', [('session_key', '=', 1)])
            with patch.object(f1_dados.urllib.request, 'urlopen', return_value=resposta(b'{"a": 1}')):
                with self.assertRaises(ValueError): f1_dados._buscar_openf1('laps', [('session_key', '=', 1)])
            with patch.object(f1_dados.urllib.request, 'urlopen', return_value=resposta(b'[{"a": 1}]' + b' ' * 50)):
                with self.assertRaises(ValueError): f1_dados._buscar_openf1('laps', [('session_key', '=', 1)], limite_bytes=20)
            with patch.object(f1_dados.urllib.request, 'urlopen', return_value=resposta(b'[{"a": 1}]')):
                self.assertEqual(f1_dados._buscar_openf1('laps', [('session_key', '=', 1)]), [{'a': 1}])

    def test_cores_de_companheiros_de_equipe_diferem(self):
        cores = f1_dados.cores_graficos_f1([1, 81, 44], self.mapa)
        self.assertEqual(cores[0], '#FF8000'); self.assertNotEqual(cores[1], cores[0]); self.assertEqual(cores[2], '#E80020')

    def test_resumo_de_voltas_marca_os_melhores_da_sessao(self):
        resumo, rec = f1_dados.resumo_voltas_f1(self.voltas, self.mapa)
        self.assertEqual(resumo.iloc[0]['Piloto'], 'NOR')
        self.assertEqual(resumo.iloc[0]['Melhor volta'], '1:30.000 🟣')
        self.assertNotIn('🟣', resumo.iloc[1]['Melhor volta'])
        self.assertEqual(resumo.iloc[0]['Volta nº'], 3)
        self.assertEqual(rec['tempo']['sigla'], 'NOR')
        self.assertEqual(resumo.iloc[0]['Volta ideal'], '1:30.000')
        self.assertTrue(resumo.iloc[0]['S1'].endswith('🟣'))

    def test_evolucao_exclui_volta_lenta_de_safety_car(self):
        ev = f1_dados.evolucao_voltas_f1(self.voltas, self.mapa, [1, 44])
        self.assertEqual(list(ev.columns), ['NOR', 'HAM'])
        self.assertTrue(pd.isna(ev.loc[5, 'NOR']))                # 140 s fica de fora
        self.assertEqual(ev.loc[3, 'NOR'], 90.0)

    def test_volta_apos_a_bandeirada_sem_tempo_nao_conta(self):
        # Caso real (Catar 2026): o OpenF1 registra a volta de desaceleração sem tempo depois da bandeirada.
        extra = {'driver_number': 1, 'lap_number': 7, 'date_start': self.iso(600), 'lap_duration': None}
        meio = dict(next(v for v in self.voltas if v['driver_number'] == 44 and v['lap_number'] == 3), lap_duration=None)
        # Caso real (Hamilton, Catar 2026): a fonte omitiu o registro de uma volta no meio da corrida.
        voltas = [v for v in self.voltas if not (v['driver_number'] == 44 and v['lap_number'] == 3)
                  and not (v['driver_number'] == 81 and v['lap_number'] == 2)] + [meio, extra]
        resumo, _ = f1_dados.resumo_voltas_f1(voltas, self.mapa)
        por_sigla = resumo.set_index('Piloto')['Voltas']
        # sem a 7ª do NOR; a volta sem tempo do meio do HAM fica; o PIA completou 6 mesmo faltando um registro
        self.assertEqual((por_sigla['NOR'], por_sigla['HAM'], por_sigla['PIA']), (6, 6, 6))
        self.assertEqual(f1_dados.tabela_voltas_piloto_f1(voltas, 1)['Volta'].tolist(), [1, 2, 3, 4, 5, 6])
        stints = [{'driver_number': 1, 'stint_number': 1, 'compound': 'HARD', 'lap_start': 1, 'lap_end': None}]
        self.assertEqual(len(f1_dados.voltas_por_pneu_f1(stints, voltas)), 6)
        self.assertEqual(len(f1_dados.sem_voltas_finais_sem_tempo_f1(voltas)), len(voltas) - 1)
        self.assertEqual(f1_dados.sem_voltas_finais_sem_tempo_f1(None), [])

    def test_tabela_de_voltas_do_piloto(self):
        t = f1_dados.tabela_voltas_piloto_f1(self.voltas, 1)
        self.assertEqual(t['Volta'].tolist(), [1, 2, 3, 4, 5, 6])
        self.assertEqual(t.loc[4, 'Saída do box'], 'sim')
        self.assertEqual(t.loc[2, 'Tempo'], '1:30.000')

    def test_posicao_ao_fim_de_cada_volta(self):
        larga = f1_dados.posicoes_por_volta_f1(self.posicoes, self.voltas)
        self.assertEqual(larga.loc[1, 1], 1.0)                    # lap 1 termina em t=95 (ainda NOR líder)
        self.assertEqual(larga.loc[3, 81], 1.0)                   # em t=200 PIA assumiu a liderança
        self.assertEqual(larga.loc[3, 1], 2.0)
        self.assertEqual(larga.loc[6, 44], 3.0)
        self.assertEqual(f1_dados._trocar_colunas_por_sigla_f1(larga, self.mapa).columns.tolist(), ['NOR', 'HAM', 'PIA'])   # ordem do número do carro: 1, 44, 81

    def test_diferenca_para_o_lider_ignora_texto_de_volta_perdida(self):
        iv = [{'driver_number': 1, 'date': self.iso(10), 'gap_to_leader': 0.0}, {'driver_number': 44, 'date': self.iso(10), 'gap_to_leader': 1.5},
              {'driver_number': 44, 'date': self.iso(300), 'gap_to_leader': '+1 LAP'}, {'driver_number': 1, 'date': self.iso(300), 'gap_to_leader': 0.0}]
        d = f1_dados.diferenca_lider_por_volta_f1(iv, self.voltas)
        self.assertEqual(d.loc[1, 44], 1.5)
        self.assertTrue(pd.isna(d.loc[4, 44]) or d.loc[4, 44] == 1.5)   # texto vira ausente; valor anterior não é inventado
        self.assertTrue(f1_dados.diferenca_lider_por_volta_f1([], self.voltas).empty)

    def test_ultrapassagens_com_volta_e_ranking(self):
        ov = [{'date': self.iso(100), 'overtaking_driver_number': 81, 'overtaken_driver_number': 1, 'position': 1},
              {'date': self.iso(250), 'overtaking_driver_number': 44, 'overtaken_driver_number': 1, 'position': 2},
              {'date': self.iso(290), 'overtaking_driver_number': 81, 'overtaken_driver_number': 44, 'position': 1}]
        lista, ranking = f1_dados.tabela_ultrapassagens_f1(ov, self.voltas, self.mapa)
        self.assertEqual(lista['Volta'].tolist(), [2, 3, 4])
        self.assertEqual(lista.iloc[0][['Ultrapassou', 'Ultrapassado']].tolist(), ['PIA', 'NOR'])
        self.assertEqual(ranking.iloc[0]['Piloto'], 'PIA'); self.assertEqual(ranking.iloc[0]['Ultrapassagens feitas'], 2)
        self.assertTrue(f1_dados.tabela_ultrapassagens_f1([], self.voltas, self.mapa)[0].empty)

    def test_pit_stops_nomes_novo_e_antigo_e_ranking(self):
        pits = [{'driver_number': 1, 'date': self.iso(180), 'lap_number': 2, 'lane_duration': 22.1, 'stop_duration': 2.4},
                {'driver_number': 44, 'date': self.iso(190), 'lap_number': 2, 'pit_duration': 23.0},
                {'driver_number': 81, 'date': self.iso(400), 'lap_number': 5, 'lane_duration': 21.5, 'stop_duration': 2.1}]
        t = f1_dados.tabela_pit_stops_f1(pits, self.mapa)
        self.assertEqual(t['Piloto'].tolist(), ['NOR', 'HAM', 'PIA'])
        self.assertEqual(t.loc[1, 'Tempo no box (s)'], 23.0)
        melhores, equipes = f1_dados.ranking_pit_stops_f1(t)
        self.assertEqual(melhores.iloc[0]['Piloto'], 'PIA')                  # menor tempo parado
        self.assertEqual(equipes.iloc[0]['Equipe'], 'McLaren')
        self.assertTrue(f1_dados.tabela_pit_stops_f1([], self.mapa).empty)

    def test_estrategia_em_quadrados(self):
        stints = [{'driver_number': 1, 'stint_number': 1, 'compound': 'MEDIUM', 'lap_start': 1, 'lap_end': 3},
                  {'driver_number': 1, 'stint_number': 2, 'compound': 'HARD', 'lap_start': 4, 'lap_end': None}]
        e = f1_dados.estrategia_texto_f1(f1_dados.voltas_por_pneu_f1(stints, self.voltas, {1: 6}), self.mapa)
        self.assertEqual(e.iloc[0]['Estratégia (1 quadrado = 1 volta)'], '🟡🟡🟡│⚪⚪⚪')
        self.assertEqual(e.iloc[0]['Paradas'], 1)

    def test_controle_de_prova_resume_ocorrencias(self):
        msgs = [{'date': self.iso(10), 'category': 'Flag', 'flag': 'YELLOW', 'message': 'YELLOW IN TRACK SECTOR 4', 'lap_number': 1},
                {'date': self.iso(20), 'category': 'SafetyCar', 'flag': None, 'message': 'SAFETY CAR DEPLOYED', 'lap_number': 2},
                {'date': self.iso(30), 'category': 'SafetyCar', 'flag': None, 'message': 'VIRTUAL SAFETY CAR DEPLOYED', 'lap_number': 3},
                {'date': self.iso(40), 'category': 'Other', 'flag': None, 'message': 'FIA STEWARDS: 5 SECOND TIME PENALTY FOR CAR 44', 'driver_number': 44},
                {'date': self.iso(50), 'category': 'Flag', 'flag': 'RED', 'message': 'RED FLAG'},
                {'date': self.iso(60), 'category': 'Other', 'flag': None, 'message': 'CAR 1 (NOR) UNDER INVESTIGATION', 'driver_number': 1}]
        t, r = f1_dados.tabela_controle_prova_f1(msgs, self.mapa)
        self.assertEqual((r['Bandeiras amarelas'], r['Bandeiras vermelhas'], r['Safety car'], r['Safety car virtual'], r['Penalidades']), (1, 1, 1, 1, 1))
        self.assertEqual(r['Investigações / anotações'], 1)
        self.assertTrue(t.iloc[0]['Bandeira'].startswith('🟡'))
        self.assertEqual(t[t['Mensagem'].str.contains('PENALTY')].iloc[0]['Piloto'], 'HAM')
        self.assertEqual(f1_dados.tabela_controle_prova_f1([], self.mapa)[0].shape[0], 0)

    def test_clima_resume_e_converte_horario(self):
        clima = [{'date': self.iso(0), 'air_temperature': 25.0, 'track_temperature': 40.0, 'humidity': 50, 'wind_speed': 2.0, 'pressure': 1010, 'rainfall': 0},
                 {'date': self.iso(60), 'air_temperature': 27.0, 'track_temperature': 44.0, 'humidity': 60, 'wind_speed': 4.5, 'pressure': 1011, 'rainfall': 1}]
        r, s = f1_dados.resumo_clima_f1(clima)
        self.assertEqual((r['ar_media'], r['pista_max'], r['vento_max'], r['minutos_chuva']), (26.0, 44.0, 4.5, 1))
        self.assertEqual(s.index[0].hour, 14)                       # 17:00 UTC = 14:00 Brasília
        self.assertEqual(f1_dados.resumo_clima_f1([])[0], {})

    def test_radio_descarta_link_inseguro_e_ordena(self):
        radios = [{'date': self.iso(30), 'driver_number': 44, 'recording_url': 'https://f1.test/b.mp3'},
                  {'date': self.iso(10), 'driver_number': 1, 'recording_url': 'https://f1.test/a.mp3'},
                  {'date': self.iso(20), 'driver_number': 1, 'recording_url': 'javascript:alert(1)'},
                  {'date': self.iso(25), 'driver_number': 1, 'recording_url': 'http://f1.test/c.mp3'}]
        itens = f1_dados.tabela_radio_f1(radios, self.mapa)
        self.assertEqual([i['url'] for i in itens], ['https://f1.test/a.mp3', 'https://f1.test/b.mp3'])
        self.assertEqual(itens[0]['hora'], '08/11 14:00:10')

    def test_grid_com_posicoes_ganhas_e_situacao(self):
        grid = [{'driver_number': 1, 'position': 3, 'lap_duration': 88.5}, {'driver_number': 81, 'position': 1, 'lap_duration': 88.0}, {'driver_number': 44, 'position': 2, 'lap_duration': None}]
        res = [{'driver_number': 1, 'position': 1}, {'driver_number': 81, 'position': 2}, {'driver_number': 44, 'position': None, 'dnf': True}]
        t = f1_dados.tabela_grid_f1(grid, res, self.mapa)
        self.assertEqual(t['Piloto'].tolist(), ['Oscar Piastri', 'Lewis Hamilton', 'Lando Norris'])
        self.assertEqual(t.set_index('Piloto').loc['Lando Norris', 'Posições ganhas/perdidas'], '▲ 2')
        self.assertEqual(t.set_index('Piloto').loc['Oscar Piastri', 'Posições ganhas/perdidas'], '▼ 1')
        self.assertEqual(t.set_index('Piloto').loc['Lewis Hamilton', 'Situação'], 'DNF')

    def test_campeonato_pilotos_e_equipes(self):
        cp = [{'driver_number': 81, 'position_current': 2, 'position_start': 3, 'points_current': 200, 'points_start': 175},
              {'driver_number': 1, 'position_current': 1, 'position_start': 1, 'points_current': 230, 'points_start': 205}]
        t = f1_dados.tabela_campeonato_pilotos_f1(cp, self.mapa)
        self.assertEqual(t['Piloto'].tolist(), ['Lando Norris', 'Oscar Piastri'])
        self.assertEqual(t.loc[1, 'Pontos na etapa'], 25); self.assertEqual(t.loc[1, 'Variação'], '▲ 1')
        te = f1_dados.tabela_campeonato_equipes_f1([{'team_name': 'McLaren', 'position_current': 1, 'position_start': 1, 'points_current': 430, 'points_start': 380}])
        self.assertEqual(te.loc[0, 'Pontos na etapa'], 50)
        self.assertTrue(f1_dados.tabela_campeonato_pilotos_f1([], self.mapa).empty)

    def test_calendario_e_dados_do_gp(self):
        gps = [{'meeting_name': 'São Paulo Grand Prix', 'date_start': '2026-11-06T14:30:00+00:00', 'date_end': '2026-11-08T20:00:00+00:00', 'circuit_short_name': 'Interlagos', 'country_name': 'Brazil', 'circuit_type': 'Permanent'},
               {'meeting_name': 'Abu Dhabi Grand Prix', 'date_start': '2026-12-04T09:30:00+00:00', 'date_end': '2026-12-06T15:00:00+00:00'},
               {'meeting_name': 'Pre-Season Testing', 'date_start': '2026-02-01T09:00:00+00:00'}]
        agora = f1_dados.fuso_br.localize(f1_dados.datetime(2026, 11, 29, 12))
        t = f1_dados.tabela_calendario_f1(gps, agora)
        self.assertEqual(t['Grande Prêmio'].tolist(), ['São Paulo', 'Abu Dhabi'])
        self.assertEqual(t['Situação'].tolist(), ['Encerrado', 'Próximo'])
        d = f1_dados.dados_gp_f1({'meeting_name': 'X Grand Prix', 'circuit_image': 'https://x.test/i.png'})
        self.assertEqual((d['oficial'], d['imagem'], d['pais']), ('X Grand Prix', 'https://x.test/i.png', None))

    def test_janela_da_volta_e_telemetria_com_distancia(self):
        j = f1_dados.janela_volta_f1(self.voltas, 1, 3)
        self.assertEqual(j[0], self.iso(95.0 + 90.2)); self.assertEqual(j[1], self.iso(95.0 + 90.2 + 90.0))
        self.assertIsNone(f1_dados.janela_volta_f1(self.voltas, 1, 99))
        p = self.telemetria_falsa(360)
        self.assertAlmostEqual(p['car']['distancia'].iloc[-1], 100 * 9.72, delta=1)   # 360 km/h = 100 m/s por 9,72 s
        self.assertTrue((p['car']['t'].diff().dropna() > 0).all())
        self.assertEqual(f1_dados.preparar_telemetria_f1([], [], self.iso(0))['car'].shape[0], 0)

    def test_comparacao_por_distancia_indica_quem_esta_a_frente(self):
        rapido, lento = self.telemetria_falsa(360)['car'], self.telemetria_falsa(300)['car']
        canais, delta = f1_dados.alinhar_por_distancia_f1({'NOR': rapido, 'HAM': lento})
        self.assertEqual(set(canais), {'speed', 'throttle', 'brake', 'n_gear', 'rpm'})
        self.assertAlmostEqual(canais['speed']['NOR'].iloc[5], 360, delta=1)
        self.assertGreater(delta.iloc[-1, 0], 0)                    # HAM − NOR > 0: NOR chega antes
        vazio_canais, vazio_delta = f1_dados.alinhar_por_distancia_f1({'A': pd.DataFrame()})
        self.assertEqual(vazio_canais, {}); self.assertTrue(vazio_delta.empty)

    def test_dominio_do_mapa_e_quadrado(self):
        d = f1_dados.dominios_mapa_f1([self.telemetria_falsa(300)['loc']])
        self.assertAlmostEqual(d[0][1] - d[0][0], d[1][1] - d[1][0])
        self.assertIsNone(f1_dados.dominios_mapa_f1([]))


class CentralOpenF1TelasTest(_DadosFalsosF1, unittest.TestCase):
    """Seções da central OpenF1 (f1_telas) com o Streamlit simulado."""

    def st_falso(self):
        st = MagicMock()
        st.columns.side_effect = lambda n, *a, **k: [MagicMock() for _ in range(n if isinstance(n, int) else len(n))]
        st.selectbox.side_effect = lambda rotulo, opcoes, **k: list(opcoes)[k.get('index', 0) or 0]
        st.multiselect.side_effect = lambda rotulo, opcoes, **k: k.get('default', [])
        st.checkbox.return_value = True
        st.slider.return_value = 10
        return st

    def fontes_falsas(self):
        base = {'laps': self.voltas, 'drivers': self.pilotos, 'position': self.posicoes,
                'stints': [{'driver_number': 1, 'stint_number': 1, 'compound': 'MEDIUM', 'lap_start': 1, 'lap_end': 3},
                           {'driver_number': 1, 'stint_number': 2, 'compound': 'HARD', 'lap_start': 4, 'lap_end': None}],
                'session_result': [{'driver_number': 1, 'position': 1, 'number_of_laps': 6, 'dnf': False}],
                'pit': [{'driver_number': 1, 'date': self.iso(180), 'lap_number': 3, 'lane_duration': 22.0, 'stop_duration': 2.3}],
                'overtakes': [{'date': self.iso(100), 'overtaking_driver_number': 81, 'overtaken_driver_number': 1, 'position': 1}],
                'race_control': [{'date': self.iso(10), 'category': 'Flag', 'flag': 'GREEN', 'message': 'GREEN LIGHT', 'lap_number': 1}],
                'weather': [{'date': self.iso(0), 'air_temperature': 25.0, 'track_temperature': 40.0, 'humidity': 50, 'wind_speed': 2.0, 'pressure': 1010, 'rainfall': 0}],
                'team_radio': [{'date': self.iso(10), 'driver_number': 1, 'recording_url': 'https://f1.test/a.mp3'}],
                'starting_grid': [{'driver_number': 1, 'position': 2, 'lap_duration': 88.5}],
                'championship_drivers': [{'driver_number': 1, 'position_current': 1, 'position_start': 2, 'points_current': 30, 'points_start': 5}],
                'championship_teams': [{'team_name': 'McLaren', 'position_current': 1, 'position_start': 1, 'points_current': 60, 'points_start': 10}]}
        return lambda endpoint, sk, extras=(): base.get(endpoint, [])

    def test_todas_as_secoes_renderizam_sem_erro_e_sem_aviso(self):
        sessao = {'session_key': 9999, 'session_name': 'Race'}
        pacote = self.telemetria_falsa(320)
        for secao in f1_telas.SECOES_SESSAO_F1[1:]:
            st = self.st_falso()
            with patch.object(f1_telas, 'st', st), patch.object(f1_telas, 'openf1_sessao', side_effect=self.fontes_falsas()), \
                 patch.object(f1_telas, 'posicoes_por_volta_openf1', return_value=f1_dados.posicoes_por_volta_f1(self.posicoes, self.voltas)), \
                 patch.object(f1_telas, 'diferenca_lider_por_volta_openf1', return_value=pd.DataFrame({1: [0.0, 0.0]}, index=[1, 2])), \
                 patch.object(f1_telas, 'telemetria_volta_openf1', return_value=pacote):
                f1_telas.tela_secao_f1(secao, sessao)
            st.warning.assert_not_called()
            self.assertTrue(st.method_calls, secao)          # a seção desenhou alguma coisa

    def test_secoes_so_de_corrida_orientam_em_treino(self):
        st = self.st_falso()
        with patch.object(f1_telas, 'st', st), patch.object(f1_telas, 'openf1_sessao', side_effect=self.fontes_falsas()):
            for secao in ('Posições e intervalos', 'Grid de largada', 'Campeonato'):
                st.info.reset_mock()
                f1_telas.tela_secao_f1(secao, {'session_key': 1, 'session_name': 'Practice 1'})
                st.info.assert_called_once()

    def test_falha_da_fonte_vira_aviso_amigavel(self):
        sessao = {'session_key': 9999, 'session_name': 'Race'}
        for erro, trecho in ((f1_dados.LimiteOpenF1('Limite de consultas gratuito do OpenF1 atingido.'), 'Limite de consultas'),
                             (f1_dados.urllib.error.URLError('rede'), 'não respondeu')):
            st = self.st_falso()
            with patch.object(f1_telas, 'st', st), patch.object(f1_telas, 'openf1_sessao', side_effect=erro):
                f1_telas.tela_secao_f1('Clima', sessao)
            self.assertIn(trecho, st.warning.call_args.args[0])

    def test_sessao_sem_dados_publicados_orienta(self):
        st = self.st_falso()
        with patch.object(f1_telas, 'st', st), patch.object(f1_telas, 'openf1_sessao', return_value=[]):
            for secao in ('Voltas e setores', 'Clima', 'Rádio das equipes', 'Controle de prova', 'Ultrapassagens', 'Estratégia e pit stops'):
                st.info.reset_mock()
                f1_telas.tela_secao_f1(secao, {'session_key': 1, 'session_name': 'Race'})
                self.assertTrue(st.info.called, secao)
            st.warning.assert_not_called()

    def test_tela_do_gp_mostra_resultado_ou_encaminha_para_a_secao(self):
        fixtures = {
            'meetings': [{'meeting_name': 'São Paulo Grand Prix', 'meeting_key': 1299, 'date_start': '2026-11-06T15:30:00+00:00',
                          'meeting_official_name': 'FORMULA 1 GRANDE PREMIO DE SAO PAULO 2026', 'circuit_short_name': 'Interlagos'}],
            'sessions': [{'session_key': 11409, 'session_name': 'Race', 'date_start': '2026-11-08T17:00:00+00:00'}],
            'session_result': [{'position': 1, 'driver_number': 1, 'duration': 5400.0, 'gap_to_leader': 0, 'number_of_laps': 6}],
            'drivers': self.pilotos, 'stints': [], 'laps': self.voltas}
        agora = f1_dados.fuso_br.localize(f1_dados.datetime(2026, 11, 9, 12))
        for secao, esperado in (('Resultado', 'dataframe'), ('Clima', 'line_chart')):
            st = self.st_falso()
            st.session_state = {}
            st.selectbox.side_effect = lambda rotulo, opcoes, secao=secao, **k: secao if rotulo == 'O que você quer ver' else list(opcoes)[k.get('index', 0) or 0]
            with patch.object(app, 'st', st), patch.object(f1_telas, 'st', st), patch.object(app, 'agora_brasilia', return_value=agora), \
                 patch.object(app, 'consultar_sessoes_openf1', side_effect=lambda rota, *_: fixtures[rota]), \
                 patch.object(f1_telas, 'openf1_sessao', side_effect=self.fontes_falsas()):
                app.tela_gp_openf1(2026)
            st.warning.assert_not_called()
            self.assertTrue(getattr(st, esperado).called, secao)
            self.assertTrue(st.expander.called)                      # cabeçalho "Sobre o GP e o circuito"
            if secao == 'Clima':
                st.dataframe.assert_not_called()                     # só a seção escolhida foi desenhada

    def test_botao_de_atualizar_limpa_tambem_o_cache_das_consultas_novas(self):
        funcoes = ('openf1_sessao', 'posicoes_por_volta_openf1', 'diferenca_lider_por_volta_openf1', 'telemetria_volta_openf1')
        falsas = {nome: MagicMock() for nome in funcoes}
        with patch.multiple(f1_fontes, **falsas):
            f1_fontes.limpar_cache_f1()
        for nome, falsa in falsas.items():
            falsa.clear.assert_called_once_with()

    def test_grid_de_largada_vem_da_classificacao_do_mesmo_evento(self):
        # Caso real: no OpenF1 o grid fica na sessão de classificação, não na da corrida.
        sessoes = [{'session_key': 501, 'session_name': 'Qualifying'}, {'session_key': 502, 'session_name': 'Race'},
                   {'session_key': 503, 'session_name': 'Sprint Qualifying'}, {'session_key': 504, 'session_name': 'Sprint'}]
        consultas = []
        def buscar(endpoint, filtros, **k):
            consultas.append((endpoint, filtros[0][2]))
            return sessoes if endpoint == 'sessions' else [{'driver_number': 1, 'position': 2}]
        with patch.object(f1_fontes, '_buscar_openf1', side_effect=buscar):
            self.assertEqual(f1_fontes.grid_de_largada_openf1(77001, 'Race'), [{'driver_number': 1, 'position': 2}])
            f1_fontes.grid_de_largada_openf1(77002, 'Sprint')
            self.assertEqual(f1_fontes.grid_de_largada_openf1(77003, 'Qualifying'), [])
            self.assertEqual(f1_fontes.grid_de_largada_openf1(None, 'Race'), [])
        self.assertIn(('starting_grid', 501), consultas); self.assertIn(('starting_grid', 503), consultas)
        self.assertNotIn(('starting_grid', 502), consultas)
        st = self.st_falso()
        with patch.object(f1_telas, 'st', st), patch.object(f1_telas, 'openf1_sessao', side_effect=self.fontes_falsas()), \
             patch.object(f1_telas, 'grid_de_largada_openf1', return_value=[{'driver_number': 1, 'position': 2, 'lap_duration': 88.5}]) as grid:
            f1_telas.tela_secao_f1('Grid de largada', {'session_key': 502, 'session_name': 'Race', 'meeting_key': 9})
        grid.assert_called_once_with(9, 'Race')
        st.dataframe.assert_called_once(); st.warning.assert_not_called()

    def test_calendario_na_tela(self):
        st = self.st_falso()
        gps = [{'meeting_name': 'São Paulo Grand Prix', 'date_start': '2026-11-06T14:30:00+00:00', 'date_end': '2026-11-08T20:00:00+00:00'}]
        with patch.object(app, 'st', st), patch.object(app, 'consultar_sessoes_openf1', return_value=gps), \
             patch.object(app, 'agora_brasilia', return_value=f1_dados.fuso_br.localize(f1_dados.datetime(2026, 11, 29, 12))):
            app.tela_calendario_f1(2026)
        st.dataframe.assert_called_once(); st.warning.assert_not_called()


class LembretesEmailTest(unittest.TestCase):
    """Lembretes por e-mail: rede e GitHub simulados (o envio real é sempre substituído)."""
    def setUp(self):
        lembretes.vincular(vars(app))
        self.agora = app.fuso_br.localize(app.datetime(2026, 12, 6, 9, 50))   # Abu Dhabi: fecha 09:59
        self.livro = pd.DataFrame()
        self.palpites = pd.DataFrame([{'Usuario': 'George Fleury', 'GP': 'Abu Dhabi', 'Tipo': 'Corrida Principal'}])
        self.enviados = []
        self.aceita = True
        def ler(arquivo):
            if arquivo == app.ARQUIVO_DADOS: return self.palpites.copy(), 'sha'
            if arquivo == app.ARQUIVO_GABARITOS: return pd.DataFrame(), 'sha'
            return self.livro.copy(), 'sha'
        def escrever(arquivo, df, sha, mensagem):
            self.livro = df.copy(); return True
        def enviar(assunto, texto, html, destino, copia_admin=True):
            self.enviados.append({'assunto': assunto, 'texto': texto, 'html': html, 'destino': destino, 'copia_admin': copia_admin})
            return self.aceita
        self.patches = [patch.object(app, 'agora_brasilia', return_value=self.agora), patch.object(app, 'BREVO_API_KEY', 'chave-de-teste'),
                        patch.object(app, '_ler_dados_remotos', side_effect=ler), patch.object(app, '_escrever_csv', side_effect=escrever),
                        patch.object(app, '_enviar_email_brevo', side_effect=enviar)]
        for p in self.patches: p.start()

    def tearDown(self):
        for p in reversed(self.patches): p.stop()

    def test_modo_teste_envia_todos_somente_ao_administrador(self):
        r = lembretes.enviar_lembretes('Abu Dhabi', 'Corrida Principal')
        esperados = len(app.participantes) - 1                        # George já palpitou
        self.assertIsNone(r['erro'])
        self.assertEqual((r['aceitos'], r['verificar'], r['cancelados'], r['ignorados']), (esperados, 0, 0, 0))
        self.assertEqual({e['destino'] for e in self.enviados}, {app.destinatario_email('qualquer@exemplo.com')})
        self.assertTrue(all(e['assunto'].startswith('[TESTE ADMIN] ') for e in self.enviados))
        self.assertTrue(all(e['copia_admin'] is False for e in self.enviados))
        self.assertEqual(len(self.livro), esperados); self.assertEqual(set(self.livro['Estado']), {'Aceito'})
        self.assertNotIn('George Fleury', set(self.livro['Usuario']))

    def test_segundo_envio_ignora_reservados_e_cancelados_podem_repetir(self):
        lembretes.enviar_lembretes('Abu Dhabi', 'Corrida Principal')
        r = lembretes.enviar_lembretes('Abu Dhabi', 'Corrida Principal')
        self.assertEqual((r['aceitos'], r['ignorados']), (0, len(app.participantes) - 1))
        self.livro['Estado'] = 'Cancelado'; self.enviados.clear()
        r = lembretes.enviar_lembretes('Abu Dhabi', 'Corrida Principal')
        self.assertEqual(r['aceitos'], len(app.participantes) - 1)

    def test_envio_nao_aceito_fica_para_conferencia_e_bloqueia_reenvio(self):
        self.aceita = False
        r = lembretes.enviar_lembretes('Abu Dhabi', 'Corrida Principal')
        self.assertEqual((r['aceitos'], r['verificar']), (0, len(app.participantes) - 1))
        self.assertEqual(set(self.livro['Estado']), {'Verificar'})
        self.enviados.clear(); self.aceita = True
        r = lembretes.enviar_lembretes('Abu Dhabi', 'Corrida Principal')
        self.assertEqual((len(self.enviados), r['ignorados']), (0, len(app.participantes) - 1))

    def test_destravado_vai_para_cada_participante_e_so_nos_30_minutos_finais(self):
        with patch.object(app, 'BLOQUEAR_EMAILS_PALPITEIROS', False):
            with patch.object(app, 'agora_brasilia', return_value=self.agora - app.timedelta(minutes=25)):
                r = lembretes.enviar_lembretes('Abu Dhabi', 'Corrida Principal')
                self.assertIn('30 minutos', r['erro']); self.assertEqual(self.enviados, [])
            r = lembretes.enviar_lembretes('Abu Dhabi', 'Corrida Principal')
        self.assertEqual(r['aceitos'], len(app.participantes) - 1)
        destinos = {e['destino'] for e in self.enviados}
        self.assertEqual(destinos, {app.emails_autorizados[u].strip() for u in app.participantes if u != 'George Fleury'})
        self.assertFalse(any(e['assunto'].startswith('[TESTE ADMIN]') for e in self.enviados))

    def test_sem_chave_ou_sessao_fechada_nao_envia(self):
        with patch.object(app, 'BREVO_API_KEY', None):
            r = lembretes.enviar_lembretes('Abu Dhabi', 'Corrida Principal')
            self.assertIn('chave Brevo', r['erro'])
        with patch.object(app, 'agora_brasilia', return_value=self.agora + app.timedelta(minutes=10)):
            r = lembretes.enviar_lembretes('Abu Dhabi', 'Corrida Principal')
            self.assertIn('encerrados', r['erro'])
        self.assertEqual(self.enviados, [])

    def test_quem_palpitou_no_meio_do_lote_e_cancelado(self):
        antes = {'n': 0}
        original = app._enviar_email_brevo.side_effect
        def enviar_e_palpitar(assunto, texto, html, destino, copia_admin=True):
            antes['n'] += 1
            if antes['n'] == 1:      # depois do 1º envio, o 2º da fila palpita
                alvo = [u for u in app.participantes if u != 'George Fleury'][1]
                self.palpites = pd.concat([self.palpites, pd.DataFrame([{'Usuario': alvo, 'GP': 'Abu Dhabi', 'Tipo': 'Corrida Principal'}])], ignore_index=True)
            return original(assunto, texto, html, destino, copia_admin)
        app._enviar_email_brevo.side_effect = enviar_e_palpitar
        r = lembretes.enviar_lembretes('Abu Dhabi', 'Corrida Principal')
        self.assertEqual(r['cancelados'], 1)
        self.assertEqual(r['aceitos'], len(app.participantes) - 2)    # 19 pendentes, 1 palpitou no meio do lote

    def test_preparar_aponta_participantes_sem_email_valido(self):
        with patch.object(app, 'emails_autorizados', {'Alaerte Fleury': 'a@x.com', 'César Gaudie': 'sem-arroba'}):
            prazo, tarefas, sem = lembretes.preparar_lembretes(self.palpites, pd.DataFrame(), 'Abu Dhabi', 'Corrida Principal')
        self.assertEqual([t['Usuario'] for t in tarefas], ['Alaerte Fleury'])
        self.assertIn('César Gaudie', sem); self.assertIn('Delvânia Belo', sem)
        with patch.object(app, 'agora_brasilia', return_value=self.agora + app.timedelta(minutes=30)):   # sessão já fechada
            self.assertEqual(lembretes.preparar_lembretes(self.palpites, pd.DataFrame(), 'Abu Dhabi', 'Corrida Principal')[1:], ([], []))

    def test_conteudo_do_email(self):
        tarefa = {'Usuario': 'Ana <Silva>', 'GP': 'Abu Dhabi', 'Tipo': 'Corrida Principal', 'Modo': 'Participantes',
                  'Limite': app.fuso_br.localize(app.datetime(2026, 12, 6, 9, 59)).isoformat(), 'Email': 'ana@x.com'}
        assunto, texto, html = lembretes.montar_email_lembrete(tarefa)
        self.assertEqual(assunto, '🏁 Palpites F1 — falta seu palpite para Abu Dhabi (Corrida Principal)')
        self.assertIn('Prazo final: 06/12/2026 às 09:59:00 (Brasília). Restam aproximadamente 9 minutos.', texto)
        self.assertIn(app.URL_PLATAFORMA, texto)
        self.assertIn('Ana &lt;Silva&gt;', html); self.assertNotIn('<Silva>', html)       # escape de HTML
        self.assertIn(f'href="{app.URL_PLATAFORMA}"', html)
        teste = dict(tarefa, Modo='Teste')
        a2, t2, _ = lembretes.montar_email_lembrete(teste)
        self.assertTrue(a2.startswith('[TESTE ADMIN] ')); self.assertTrue(t2.startswith('Prévia de lembrete para Ana <Silva>.'))


class LembretesEmailTelaTest(unittest.TestCase):
    """Painel de lembretes por e-mail com o Streamlit simulado."""
    def setUp(self):
        lembretes.vincular(vars(app))

    def executar(self, clique=False, chave='chave-de-teste', resumo=None, bloquear=True, agora=None):
        st = MagicMock()
        st.selectbox.side_effect = lambda rotulo, opcoes, **k: list(opcoes)[0]
        st.button.return_value = clique
        palpites = pd.DataFrame([{'Usuario': 'George Fleury', 'GP': 'Abu Dhabi', 'Tipo': 'Corrida Principal'}])
        agora = agora or app.fuso_br.localize(app.datetime(2026, 12, 5, 20, 0))
        def ler(arquivo): return (palpites if arquivo == app.ARQUIVO_DADOS else pd.DataFrame()), 'sha'
        envio = MagicMock(return_value=resumo or {'aceitos': 3, 'verificar': 0, 'cancelados': 0, 'ignorados': 0, 'sem_email': [], 'erro': None})
        with patch.object(lembretes_telas, 'st', st), patch.object(app, 'ler_dados', side_effect=ler), patch.object(app, 'agora_brasilia', return_value=agora), \
             patch.object(app, 'BREVO_API_KEY', chave), patch.object(app, 'BLOQUEAR_EMAILS_PALPITEIROS', bloquear), \
             patch.object(app, 'gps_disponiveis_palpite', return_value=['Abu Dhabi']), \
             patch.object(app, 'sessoes_disponiveis', return_value=['Corrida Principal']), patch.object(lembretes_telas, 'enviar_lembretes', envio):
            lembretes_telas.admin_lembretes()
        return st, envio

    def test_painel_em_modo_teste_lista_destinos_e_libera_o_botao(self):
        st, envio = self.executar()
        self.assertIn('Modo de testes ativo', st.info.call_args_list[0].args[0])
        self.assertIn(app.EMAIL_ADMIN, st.info.call_args_list[0].args[0])
        self.assertEqual(len(st.dataframe.call_args_list[0].args[0]), len(app.participantes) - 1)
        self.assertEqual(st.button.call_args.kwargs['key'], 'enviar_lembretes')
        self.assertFalse(st.button.call_args.kwargs['disabled'])
        envio.assert_not_called(); st.error.assert_not_called()

    def test_botao_fica_desabilitado_sem_chave_e_fora_da_janela(self):
        st, _ = self.executar(chave=None)
        self.assertTrue(st.button.call_args.kwargs['disabled'])
        st, _ = self.executar(bloquear=False)                       # destravado e faltam horas: fora da janela de 30 minutos
        self.assertTrue(st.button.call_args.kwargs['disabled'])
        self.assertTrue(any('30 minutos finais' in c.args[0] for c in st.info.call_args_list))

    def test_clique_envia_e_mostra_o_resumo(self):
        st, envio = self.executar(clique=True)
        envio.assert_called_once_with('Abu Dhabi', 'Corrida Principal')
        self.assertTrue(any('Aceitos pelo Brevo: 3' in c.args[0] for c in st.info.call_args_list))
        st.error.assert_not_called()
        st, envio = self.executar(clique=True, resumo={'aceitos': 0, 'verificar': 0, 'cancelados': 0, 'ignorados': 0, 'sem_email': [], 'erro': 'Configure a chave Brevo antes de enviar lembretes.'})
        self.assertIn('chave Brevo', st.error.call_args.args[0])


class LembretesIsoladosTest(unittest.TestCase):
    """Módulo de lembretes sozinho: sem Streamlit e sem app.py. O ambiente é um espaço de nomes falso."""
    def setUp(self):
        fuso = lembretes.pytz.timezone('America/Sao_Paulo')
        self.limite = fuso.localize(lembretes.datetime(2026, 12, 6, 9, 59))
        self.agora = fuso.localize(lembretes.datetime(2026, 12, 6, 9, 50))
        self.participantes = ['Ana Lima', 'Beto Souza', 'Carla Dias', 'Davi Melo']
        self.palpites = pd.DataFrame([{'Usuario': 'Ana Lima', 'GP': 'Abu Dhabi', 'Tipo': 'Corrida Principal'}])
        self.livro = pd.DataFrame()
        self.emails = []
        self.salvos = []
        def ler(arquivo): return (self.palpites.copy() if arquivo == 'palpites.csv' else (pd.DataFrame() if arquivo == 'gabaritos.csv' else self.livro.copy())), 'sha'
        def alterar(transformar, arquivo, colunas):
            novo, contexto = transformar(self.livro.copy())
            if novo is not None:
                self.livro = novo.copy()
            return contexto
        def enviar_email(assunto, texto, html, destino, copia_admin=True):
            self.emails.append((destino, assunto)); return True
        self.ambiente = {
            'AGENDA_F1_2026': [], 'ARQUIVO_DADOS': 'palpites.csv', 'ARQUIVO_GABARITOS': 'gabaritos.csv',
            'BLOQUEAR_EMAILS_PALPITEIROS': True, 'BLOQUEAR_WHATSAPP_PALPITEIROS': True, 'BREVO_API_KEY': 'chave', 'EMAIL_ADMIN': 'admin@exemplo.com',
            'URL_PLATAFORMA': 'https://bolao.exemplo/', 'WHATSAPP_API_VERSAO': 'v23.0', 'WHATSAPP_IDIOMA': 'pt_BR', 'WHATSAPP_MODELO': 'lembrete_palpite',
            'WHATSAPP_NUMERO_ADMIN': '5562988887777', 'WHATSAPP_PHONE_ID': '123', 'WHATSAPP_TOKEN': 'token',
            '_alterar_livro_apuracao': alterar, '_endereco_email_simples': lambda e: '@' in e, '_enviar_email_brevo': enviar_email,
            '_ler_dados_remotos': ler, 'agora_brasilia': lambda agora=None: self.agora, 'configuracao': lambda nome, padrao=None: padrao,
            'destinatario_email': lambda e: 'admin@exemplo.com', 'emails_autorizados': {p: p.split()[0].lower() + '@exemplo.com' for p in self.participantes},
            'estado_prazo_palpite': lambda gp, tipo, gab, agora=None, agenda=None: {'aberto': True, 'inicio': None, 'limite': self.limite, 'motivo': ''},
            'fuso_br': fuso, 'gps_disponiveis_palpite': lambda g: ['Abu Dhabi'], 'ler_dados': ler, 'logger': __import__('logging').getLogger('teste'),
            'participantes': self.participantes, 'sessoes_disponiveis': lambda gp: ['Corrida Principal']}
        lembretes.vincular(self.ambiente)

    def test_ligacao_incompleta_falha_na_partida_com_mensagem_clara(self):
        incompleto = dict(self.ambiente); del incompleto['BREVO_API_KEY']; del incompleto['participantes']
        with self.assertRaises(RuntimeError) as erro:
            lembretes.vincular(incompleto)
        self.assertIn('BREVO_API_KEY', str(erro.exception)); self.assertIn('participantes', str(erro.exception))
        self.assertEqual(set(lembretes.DEPENDENCIAS), set(self.ambiente))     # o contrato é exatamente este

    def test_uso_sem_ligar_da_erro_explicativo(self):
        with self.assertRaises(AttributeError) as erro:
            lembretes._Contexto().participantes
        self.assertIn('vinculado', str(erro.exception))

    def test_lembrete_por_email_funciona_so_com_o_ambiente_falso(self):
        r = lembretes.enviar_lembretes('Abu Dhabi', 'Corrida Principal')
        self.assertIsNone(r['erro']); self.assertEqual(r['aceitos'], 3)           # Ana já palpitou
        self.assertEqual({d for d, _ in self.emails}, {'admin@exemplo.com'})      # modo teste: só o administrador
        self.assertEqual(set(self.livro['Estado']), {'Aceito'})
        self.assertEqual(lembretes.enviar_lembretes('Abu Dhabi', 'Corrida Principal')['ignorados'], 3)

    def test_lembrete_por_whatsapp_funciona_so_com_o_ambiente_falso(self):
        enviados = []
        def falso(telefone, parametros): enviados.append((telefone, parametros)); return 'Aceito', ''
        with patch.object(lembretes, '_enviar_whatsapp_modelo', side_effect=falso):
            r = lembretes.enviar_lembretes_whatsapp('Abu Dhabi', 'Corrida Principal')
        self.assertIsNone(r['erro']); self.assertEqual(r['aceitos'], 3)
        self.assertEqual({t for t, _ in enviados}, {'5562988887777'})
        self.assertTrue(all(p[0].startswith('[TESTE] ') for _, p in enviados))
        self.assertEqual(set(self.livro['Telefone_final']), {'7777'})

    def test_modo_teste_limita_o_lote_mesmo_com_muitos_pendentes(self):
        self.participantes.extend(['Edu Reis', 'Fabi Nunes', 'Gil Prado'])          # 6 pendentes
        enviados = []
        def falso(telefone, parametros): enviados.append(telefone); return 'Aceito', ''
        with patch.object(lembretes, '_enviar_whatsapp_modelo', side_effect=falso):
            r = lembretes.enviar_lembretes_whatsapp('Abu Dhabi', 'Corrida Principal')
        self.assertEqual((r['aceitos'], r['limitados'], len(enviados)), (lembretes.LIMITE_TESTE_WHATSAPP, 3, 3))

    def test_destravado_usa_o_telefone_de_cada_participante(self):
        self.ambiente['BLOQUEAR_WHATSAPP_PALPITEIROS'] = False
        enviados = []
        def falso(telefone, parametros): enviados.append(telefone); return 'Aceito', ''
        with patch.object(lembretes, '_telefones_whatsapp', return_value={'Beto Souza': '(62) 98888-5678', 'Carla Dias': '62999991234'}), \
             patch.object(lembretes, '_enviar_whatsapp_modelo', side_effect=falso):
            r = lembretes.enviar_lembretes_whatsapp('Abu Dhabi', 'Corrida Principal')
        self.assertEqual(sorted(enviados), ['5562988885678', '5562999991234'])
        self.assertEqual(r['aceitos'], 2)

    def test_configuracao_mudada_no_ambiente_vale_na_hora(self):
        self.ambiente['BREVO_API_KEY'] = None                # o ambiente muda depois da ligação: o módulo enxerga
        self.assertIn('chave Brevo', lembretes.enviar_lembretes('Abu Dhabi', 'Corrida Principal')['erro'])


class LigacaoDosLembretesNoAppTest(unittest.TestCase):
    def test_importar_o_app_liga_o_modulo_de_lembretes(self):
        """Num processo novo, só importar o app já deixa os lembretes prontos (é o que o Streamlit faz na partida)."""
        import subprocess
        codigo = ("import app, lembretes\n"
                  "assert lembretes.ctx.participantes is app.participantes\n"
                  "assert lembretes.ctx.ler_dados is app.ler_dados\n"
                  "assert lembretes.ctx.WHATSAPP_MODELO == app.WHATSAPP_MODELO\n"
                  "print('LIGADO')\n")
        env = dict(os.environ, PYTHONPATH=os.pathsep.join(p for p in sys.path if p))
        r = subprocess.run([sys.executable, '-c', codigo], capture_output=True, text=True, cwd=str(ROOT), env=env, timeout=120)
        self.assertIn('LIGADO', r.stdout, r.stderr[-800:])


class GabaritoOpenF1Test(unittest.TestCase):
    """Regras de conversão do resultado do OpenF1 em gabarito (gabarito_openf1.py, sem Streamlit)."""
    PILOTOS = ['', 'Max Verstappen', 'Lando Norris', 'Oscar Piastri', 'Nico Hülkenberg', 'Sergio Pérez', 'Rafael Câmara',
               'George Russell', 'Kimi Antonelli', 'Lewis Hamilton', 'Charles Leclerc', 'Lance Stroll', 'Nenhum / Outro']
    SIGLAS = {1: ('Lando', 'Norris', 'NOR'), 3: ('Max', 'Verstappen', 'VER'), 81: ('Oscar', 'Piastri', 'PIA'),
              27: ('Nico', 'Hulkenberg', 'HUL'), 11: ('Sergio', 'Perez', 'PER'), 30: ('Rafael', 'Camara', 'CAM'),
              63: ('George', 'Russell', 'RUS'), 12: ('Andrea Kimi', 'Antonelli', 'ANT'), 44: ('Lewis', 'Hamilton', 'HAM'),
              16: ('Charles', 'Leclerc', 'LEC'), 18: ('Lance', 'Stroll', 'STR'), 99: ('Jack', 'Reserva', 'RES')}

    def setUp(self):
        self.pilotos = {n: {'driver_number': n, 'first_name': a, 'last_name': b, 'name_acronym': c} for n, (a, b, c) in self.SIGLAS.items()}
        ordem = [1, 3, 81, 27, 11, 30, 63, 12, 44, 16]
        self.resultado = [{'driver_number': n, 'position': i, 'number_of_laps': 57} for i, n in enumerate(ordem, 1)]
        self.resultado += [{'driver_number': 18, 'position': None, 'number_of_laps': 20, 'dnf': True},
                           {'driver_number': 99, 'position': None, 'number_of_laps': 40, 'dnf': True}]
        self.voltas = [{'driver_number': 1, 'lap_duration': 90.5}, {'driver_number': 12, 'lap_duration': 89.9},
                       {'driver_number': 3, 'lap_duration': None}]
        # Largada: Hamilton (P9 na chegada) largou em 18º: +9, o maior ganho. Stroll largou em 20º mas abandonou.
        largada = {1: 2, 3: 1, 81: 3, 27: 5, 11: 6, 30: 9, 63: 8, 12: 10, 44: 18, 16: 7, 18: 20, 99: 4}
        self.grid = [{'driver_number': n, 'position': p} for n, p in largada.items()]

    def corrida(self, resultado=None, voltas=None, grid=None):
        return gabarito_openf1.gabarito_da_sessao('Corrida Principal', self.resultado if resultado is None else resultado,
                                                  self.pilotos, self.voltas if voltas is None else voltas, self.PILOTOS,
                                                  self.grid if grid is None else grid)

    def test_corrida_completa_com_nomes_do_bolao_e_acentos(self):
        valores, pendencias, avisos = self.corrida()
        self.assertEqual([valores[f'P{i}'] for i in range(1, 11)],
                         ['Lando Norris', 'Max Verstappen', 'Oscar Piastri', 'Nico Hülkenberg', 'Sergio Pérez', 'Rafael Câmara',
                          'George Russell', 'Kimi Antonelli', 'Lewis Hamilton', 'Charles Leclerc'])
        self.assertEqual(valores['VoltaRapida'], 'Kimi Antonelli')
        self.assertEqual(valores['PrimeiroAbandono'], 'Lance Stroll')            # menos voltas entre os abandonos
        self.assertEqual(valores['MaisUltrapassagens'], 'Lewis Hamilton')        # largou 18º, chegou 9º: +9
        self.assertEqual(pendencias, [])
        self.assertTrue(any('HAM ganhou 9 posições' in a for a in avisos))
        self.assertEqual(set(valores), set(app.campos_sessao('Corrida Principal')))

    def test_mais_ultrapassagens_e_largada_menos_chegada(self):
        # Quem abandonou não conta, mesmo tendo largado lá atrás (Stroll, 20º).
        ganhos = gabarito_openf1.mais_posicoes_ganhas(self.resultado, self.grid)
        self.assertEqual(ganhos[0], (9, 44)); self.assertNotIn(18, [n for _, n in ganhos])
        # Empate no maior ganho: vale quem terminou à frente (Hamilton P9 x Leclerc P10, ambos +9).
        empate = self.grid + [{'driver_number': 16, 'position': 19}]          # Leclerc: 19º → 10º, também +9
        valores, pendencias, avisos = self.corrida(grid=[g for g in empate if not (g['driver_number'] == 16 and g['position'] == 7)])
        self.assertEqual(valores['MaisUltrapassagens'], 'Lewis Hamilton')
        self.assertTrue(any('empate entre' in a and 'HAM (P9)' in a for a in avisos))
        self.assertFalse(any('Mais ultrapassagens' in p for p in pendencias))
        # A ordem de chegada decide, não a ordem em que vieram da fonte.
        valores, _, _ = self.corrida(resultado=list(reversed(self.resultado)),
                                     grid=[g for g in empate if not (g['driver_number'] == 16 and g['position'] == 7)])
        self.assertEqual(valores['MaisUltrapassagens'], 'Lewis Hamilton')
        # Sem grid publicado ou ninguém ganhando posições: manual.
        valores, pendencias, _ = self.corrida(grid=[])
        self.assertEqual(valores['MaisUltrapassagens'], ''); self.assertTrue(any('grid de largada' in p for p in pendencias))
        igual = [{'driver_number': r['driver_number'], 'position': r['position']} for r in self.resultado if r.get('position')]
        valores, pendencias, _ = self.corrida(grid=igual)
        self.assertEqual(valores['MaisUltrapassagens'], ''); self.assertTrue(any('nenhum piloto' in p for p in pendencias))

    def test_pole_e_sprint(self):
        quali = [{'driver_number': 63, 'position': 1}, {'driver_number': 1, 'position': 2}]
        self.assertEqual(gabarito_openf1.gabarito_da_sessao('Qualy Sprint (Pole)', quali, self.pilotos, [], self.PILOTOS)[0], {'Pole': 'George Russell'})
        valores, pendencias, _ = gabarito_openf1.gabarito_da_sessao('Corrida Sprint', self.resultado, self.pilotos, [], self.PILOTOS)
        self.assertEqual(set(valores), {f'P{i}' for i in range(1, 9)})
        self.assertEqual((valores['P1'], valores['P8'], pendencias), ('Lando Norris', 'Kimi Antonelli', []))

    def test_pole_e_de_quem_fez_o_tempo_mesmo_punido_no_grid(self):
        # Caso real (Las Vegas 2026): Antonelli fez a pole e largou em 6º por punição; Verstappen largou em 1º.
        sessoes = [{'session_key': 900, 'session_name': 'Qualifying', 'date_end': '2026-11-21T05:00:00+00:00'}]
        reunioes = [{'meeting_key': 1, 'meeting_name': 'Las Vegas Grand Prix', 'location': 'Las Vegas', 'date_start': '2026-11-20T00:30:00+00:00'}]
        consultas = []
        def buscar(endpoint, filtros, **k):
            consultas.append(endpoint)
            return {'session_result': [{'driver_number': 12, 'position': 1}, {'driver_number': 3, 'position': 2}],
                    'starting_grid': [{'driver_number': 3, 'position': 1}, {'driver_number': 12, 'position': 6}],
                    'drivers': [self.pilotos[12], self.pilotos[3]]}.get(endpoint, [])
        with patch.object(gabarito_openf1.f1_dados, '_buscar_openf1', side_effect=buscar):
            r = gabarito_openf1.buscar_gabarito('Las Vegas', 'Classificação Principal (Pole)', 2026, self.PILOTOS,
                                                gabarito_openf1.datetime.fromisoformat('2026-12-01T12:00:00+00:00'), reunioes, {1: sessoes})
        self.assertEqual(r['valores'], {'Pole': 'Kimi Antonelli'})
        self.assertNotIn('starting_grid', consultas)              # a pole nunca olha o grid de largada

    def test_quem_nao_largou_deixa_o_abandono_para_o_organizador(self):
        resultado = self.resultado + [{'driver_number': 30 + 70, 'position': None, 'number_of_laps': 0, 'dns': True}]
        self.pilotos[100] = {'driver_number': 100, 'last_name': 'Bottas', 'name_acronym': 'BOT'}
        valores, pendencias, _ = self.corrida(resultado)
        self.assertEqual(valores['PrimeiroAbandono'], '')
        texto = ' '.join(pendencias)
        self.assertIn('BOT não largou', texto); self.assertIn('STR (volta 20)', texto)

    def test_empate_na_mesma_volta_e_ninguem_abandonando_ficam_em_branco(self):
        resultado = self.resultado + [{'driver_number': 16 + 1000, 'position': None, 'number_of_laps': 20, 'dnf': True}]
        self.pilotos[1016] = {'driver_number': 1016, 'last_name': 'Alonso', 'name_acronym': 'ALO'}
        valores, pendencias, _ = self.corrida(resultado)
        self.assertEqual(valores['PrimeiroAbandono'], '')
        self.assertTrue(any('STR, ALO' in p and 'mesma volta' in p for p in pendencias))
        sem_abandono = [r for r in self.resultado if not r.get('dnf')]
        valores, pendencias, _ = self.corrida(sem_abandono)
        self.assertEqual(valores['PrimeiroAbandono'], '')
        self.assertTrue(any('ninguém abandonou' in p for p in pendencias))

    def test_desclassificado_nao_conta_como_abandono(self):
        resultado = self.resultado + [{'driver_number': 99, 'position': None, 'number_of_laps': 3, 'dnf': True, 'dsq': True}]
        resultado = [r for r in resultado if not (r['driver_number'] == 99 and not r.get('dsq'))]
        self.assertEqual(self.corrida(resultado)[0]['PrimeiroAbandono'], 'Lance Stroll')

    def test_piloto_fora_da_lista_e_empate_de_volta_viram_pendencia(self):
        resultado = [dict(r, driver_number=99) if r['position'] == 3 else r for r in self.resultado if r['driver_number'] != 99]
        valores, pendencias, _ = self.corrida(resultado, voltas=[{'driver_number': 1, 'lap_duration': 90.0}, {'driver_number': 3, 'lap_duration': 90.0}])
        self.assertEqual(valores['P3'], ''); self.assertEqual(valores['VoltaRapida'], '')
        texto = ' '.join(pendencias)
        self.assertIn('RES não está na lista', texto); self.assertIn('empate exato', texto)
        self.assertEqual(self.corrida(voltas=[])[0]['VoltaRapida'], '')

    def test_resultado_incompleto_nao_gera_gabarito(self):
        with self.assertRaises(gabarito_openf1.ResultadoIndisponivel):
            self.corrida(self.resultado[:7])
        with self.assertRaises(gabarito_openf1.ResultadoIndisponivel):
            gabarito_openf1.gabarito_da_sessao('Classificação Principal (Pole)', [], self.pilotos, [], self.PILOTOS)

    def test_localizar_sessao_gps_recentes_e_espera_apos_a_sessao(self):
        utc = gabarito_openf1.datetime.fromisoformat
        reunioes = [{'meeting_key': 1, 'meeting_name': 'Qatar Grand Prix', 'location': 'Lusail', 'date_start': '2026-11-27T13:30:00+00:00', 'date_end': '2026-11-29T18:00:00+00:00'},
                    {'meeting_key': 2, 'meeting_name': 'Abu Dhabi Grand Prix', 'location': 'Yas Marina', 'date_start': '2026-12-04T09:30:00+00:00', 'date_end': '2026-12-06T15:00:00+00:00'},
                    {'meeting_key': 3, 'meeting_name': 'Pre-Season Testing', 'location': 'Lusail', 'date_start': '2026-02-11T07:00:00+00:00'},
                    {'meeting_key': 4, 'meeting_name': 'Las Vegas Grand Prix', 'location': 'Las Vegas', 'date_start': '2026-11-20T00:30:00+00:00', 'date_end': '2026-11-22T06:00:00+00:00'}]
        agora = utc('2026-12-01T12:00:00+00:00')
        self.assertEqual(gabarito_openf1.gps_recentes(reunioes, agora), ['Catar', 'Las Vegas'])
        self.assertEqual(gabarito_openf1.gps_recentes(reunioes, agora, gabarito_openf1.timedelta(days=5)), ['Catar'])
        sessoes = {1: [{'session_key': 10, 'session_name': 'Qualifying', 'date_end': '2026-11-28T19:00:00+00:00'},
                       {'session_key': 11, 'session_name': 'Race', 'date_end': '2026-11-29T17:30:00+00:00'}]}
        self.assertEqual(gabarito_openf1.localizar_sessao('Catar', 'Corrida Principal', 2026, reunioes, sessoes)['session_key'], 11)
        self.assertIsNone(gabarito_openf1.localizar_sessao('Catar', 'Corrida Sprint', 2026, reunioes, sessoes))
        self.assertIsNone(gabarito_openf1.localizar_sessao('GP inventado', 'Corrida Principal', 2026, reunioes, sessoes))
        corrida = sessoes[1][1]
        self.assertFalse(gabarito_openf1.sessao_concluida(corrida, utc('2026-11-29T19:00:00+00:00')))   # só 1h30 depois
        self.assertTrue(gabarito_openf1.sessao_concluida(corrida, utc('2026-11-29T19:31:00+00:00')))

    def test_todos_os_gps_do_bolao_tem_local_no_openf1(self):
        self.assertEqual(set(gabarito_openf1.LOCAL_OPENF1), set(app.lista_gps))
        self.assertEqual(set(gabarito_openf1.SESSAO_OPENF1), set(app.SESSOES))


class HomologacaoAutomaticaTest(unittest.TestCase):
    """Gravação automática no app: nunca substitui gabarito existente e nunca derruba a página."""
    def setUp(self):
        self.arquivo = pd.DataFrame([{'GP': 'Las Vegas', 'Tipo': 'Corrida Principal', 'P1': 'Max Verstappen'}])
        self.gravacoes = []
        def ler(nome): return self.arquivo.copy(), 'sha'
        def escrever(nome, df, sha, mensagem):
            self.gravacoes.append(mensagem); self.arquivo = df.copy(); return True
        self.agora = app.fuso_br.localize(app.datetime(2026, 12, 1, 12))
        app._estado_homologacao_automatica()['ultima'] = None
        self.patches = [patch.object(app, '_ler_dados_remotos', side_effect=ler), patch.object(app, '_escrever_csv', side_effect=escrever),
                        patch.object(app, 'GITHUB_TOKEN', 'token-de-teste')]
        for p in self.patches: p.start()

    def tearDown(self):
        for p in reversed(self.patches): p.stop()
        app._estado_homologacao_automatica()['ultima'] = None

    def test_grava_com_origem_e_nao_substitui_o_que_ja_existe(self):
        self.assertTrue(app.salvar_gabarito_automatico('Catar', 'Corrida Principal', {'P1': 'Kimi Antonelli', 'MaisUltrapassagens': ''}))
        linha = app.ultimo_registro(self.arquivo, 'Catar', 'Corrida Principal')
        self.assertEqual((linha['P1'], linha['Origem']), ('Kimi Antonelli', app.ORIGEM_AUTOMATICA))
        self.assertIn('Gabarito automático (OpenF1): Catar (Corrida Principal)', self.gravacoes[0])
        self.assertFalse(app.salvar_gabarito_automatico('Las Vegas', 'Corrida Principal', {'P1': 'Lando Norris'}))
        self.assertEqual(app.ultimo_registro(self.arquivo, 'Las Vegas', 'Corrida Principal')['P1'], 'Max Verstappen')
        self.assertEqual(len(self.gravacoes), 1)

    def test_gabarito_manual_salvo_depois_perde_a_marca_de_automatico(self):
        app.salvar_gabarito_automatico('Catar', 'Corrida Principal', {'P1': 'Kimi Antonelli'})
        with patch.object(app, 'registrar_historico'):
            app.guardar_dados({'GP': 'Catar', 'Tipo': 'Corrida Principal', 'P1': 'Kimi Antonelli', 'MaisUltrapassagens': 'Max Verstappen'}, app.ARQUIVO_GABARITOS)
        linha = app.ultimo_registro(self.arquivo, 'Catar', 'Corrida Principal')
        self.assertEqual(linha['MaisUltrapassagens'], 'Max Verstappen'); self.assertTrue(pd.isna(linha.get('Origem')))
        self.assertEqual(len(self.arquivo.loc[self.arquivo['GP'] == 'Catar']), 1)

    def rodar(self, buscar, recentes=('Catar', 'Las Vegas')):
        with patch.object(gabarito_openf1.f1_dados, '_buscar_openf1', return_value=[]), \
             patch.object(gabarito_openf1, 'gps_recentes', return_value=list(recentes)), \
             patch.object(gabarito_openf1, 'buscar_gabarito', side_effect=buscar) as busca:
            rodada = app.homologar_automaticamente(self.agora)
        return rodada, busca

    def test_rodada_lanca_so_sessoes_recentes_sem_gabarito(self):
        def buscar(gp, tipo, *a, **k):
            if tipo == 'Corrida Principal':
                return {'valores': {'P1': 'Kimi Antonelli', 'MaisUltrapassagens': ''}, 'pendencias': ['Mais ultrapassagens: manual.'], 'avisos': []}
            raise gabarito_openf1.ResultadoIndisponivel('A fonte ainda não publicou o resultado desta sessão.')
        rodada, busca = self.rodar(buscar)
        consultados = {(c.args[0], c.args[1]) for c in busca.call_args_list}
        self.assertEqual(consultados, {('Catar', 'Classificação Principal (Pole)'), ('Catar', 'Corrida Principal'),
                                       ('Las Vegas', 'Classificação Principal (Pole)')})          # Las Vegas corrida já existe
        situacao = {(r['GP'], r['Tipo']): r['Situação'] for r in rodada}
        self.assertEqual(situacao[('Catar', 'Corrida Principal')], 'Homologado')
        self.assertEqual(situacao[('Catar', 'Classificação Principal (Pole)')], 'Aguardando')
        self.assertEqual(app.ultimo_registro(self.arquivo, 'Catar', 'Corrida Principal')['P1'], 'Kimi Antonelli')
        self.assertEqual(app.ultimo_registro(self.arquivo, 'Las Vegas', 'Corrida Principal')['P1'], 'Max Verstappen')

    def test_respeita_o_intervalo_entre_verificacoes(self):
        _, busca = self.rodar(lambda *a, **k: (_ for _ in ()).throw(gabarito_openf1.ResultadoIndisponivel('x')))
        self.assertTrue(busca.called)
        _, busca = self.rodar(lambda *a, **k: None)
        busca.assert_not_called()                                   # menos de 10 minutos depois: não consulta

    def test_falha_da_fonte_nunca_chega_a_pagina(self):
        with patch.object(gabarito_openf1.f1_dados, '_buscar_openf1', side_effect=gabarito_openf1.f1_dados.LimiteOpenF1('limite')):
            rodada = app.homologar_automaticamente(self.agora)
        self.assertEqual(rodada[0]['Situação'], 'Adiada'); self.assertEqual(self.gravacoes, [])
        self.assertFalse(app._estado_homologacao_automatica()['lock'].locked())
        with patch.object(app, 'GITHUB_TOKEN', None):
            app._estado_homologacao_automatica()['ultima'] = None
            self.assertEqual(app.homologar_automaticamente(self.agora), [])

    def test_painel_preenche_o_formulario_com_o_openf1(self):
        st = MagicMock(); st.session_state = {}
        st.columns.side_effect = lambda n, *a, **k: [MagicMock() for _ in range(n if isinstance(n, int) else len(n))]
        st.selectbox.side_effect = lambda rotulo, opcoes, **k: 'Catar' if rotulo == 'Grande Prêmio' else ('Corrida Principal' if rotulo == 'Sessão' else list(opcoes)[k.get('index', 0) or 0])
        st.button.side_effect = lambda rotulo, **k: rotulo.startswith('Buscar o resultado')
        st.form_submit_button.return_value = False
        resultado = {'valores': {'P1': 'Kimi Antonelli', 'VoltaRapida': 'Kimi Antonelli', 'MaisUltrapassagens': ''},
                     'pendencias': ['Mais ultrapassagens: preencha manualmente.'], 'avisos': [], 'fim': '2026-11-29T17:30:00+00:00'}
        with patch.object(app, 'st', st), patch.object(app, 'ler_dados', return_value=(self.arquivo, 'sha')), \
             patch.object(app, 'agora_brasilia', return_value=self.agora), patch.object(gabarito_openf1, 'buscar_gabarito', return_value=resultado):
            app.admin_gabarito()
        self.assertEqual(st.form.call_args.args[0], 'gabarito_Catar_Corrida Principal_openf1')
        escolhidos = {c.kwargs['key']: c.kwargs.get('index') for c in st.selectbox.call_args_list if 'key' in c.kwargs}
        p1 = escolhidos['gabarito_Catar_Corrida Principal_openf1_P1']
        self.assertEqual(app.opcoes_pilotos('Kimi Antonelli', historico=True)[p1], 'Kimi Antonelli')
        self.assertTrue(any('Mais ultrapassagens' in c.args[0] for c in st.warning.call_args_list))


class ResultadosGrupoTest(unittest.TestCase):
    """Textos e pódio do GP para o grupo (resultados_grupo.py), sem Streamlit."""
    EQUIPES = {'Ana':'Equipe A','Bia':'Equipe A','Caio':'Equipe B','Duda':'Equipe B','Eva':'Equipe C'}

    def setUp(self):
        # Japão já apurado; no Canadá a Duda passa todo mundo e a Eva não palpitou.
        self.matriz = pd.DataFrame({'Ana':[300,100],'Bia':[200,250],'Caio':[100,250],'Duda':[50,400],'Eva':[10,0]},
                                   index=['Japão','Canadá'],dtype=float)
        self.palpites = pd.DataFrame([{'GP':gp,'Usuario':u} for gp in ('Japão','Canadá') for u in self.EQUIPES if not (gp=='Canadá' and u=='Eva')])

    def test_resultado_do_gp_so_com_quem_palpitou_e_empate_dividindo_posicao(self):
        linhas = resultados_grupo.resultado_do_gp(self.matriz, self.palpites, 'Canadá', self.EQUIPES)
        self.assertEqual([(r['Usuario'],r['Pontos'],r['Posição']) for r in linhas],
                         [('Duda',400,1),('Bia',250,2),('Caio',250,2),('Ana',100,4)])
        texto = resultados_grupo.texto_resultado_gp('Canadá', linhas, rodada=5, total_rodadas=23)
        self.assertIn('🇨🇦 GP DO CANADÁ',texto); self.assertIn('Rodada 5 de 23',texto)
        self.assertIn('🥇 *Duda* — 400 pts',texto); self.assertIn('🥈 *Bia* — 250 pts',texto); self.assertIn('🥈 *Caio*',texto)
        self.assertIn('4º *Ana* — 100 pts',texto); self.assertNotIn('Eva',texto)

    def test_classificacao_ate_o_gp_com_variacao_e_quem_mais_subiu(self):
        geral = resultados_grupo.classificacao_ate(self.matriz, 'Canadá', list(self.EQUIPES))
        self.assertEqual([(r['Usuario'],r['Pontos'],r['Variação']) for r in geral],
                         [('Bia',450,1),('Duda',450,3),('Ana',400,-2),('Caio',350,-1),('Eva',10,0)])
        self.assertEqual([r['Posição'] for r in geral],[1,1,3,4,5])
        self.assertEqual([r['Usuario'] for r in resultados_grupo.quem_mais_subiu(geral)],['Duda','Bia'])
        texto = resultados_grupo.texto_classificacao_geral('Canadá', geral, rodada=5)
        self.assertIn('🥇 *Duda* — 450 pts 🔼3',texto); self.assertIn('🥉 *Ana* — 400 pts 🔻2',texto)
        self.assertIn('1. Duda — +3 posições',texto); self.assertIn('2. Bia — +1 posição',texto)
        # Um GP antigo soma só até ele, sem os pontos dos seguintes.
        japao = resultados_grupo.classificacao_ate(self.matriz, 'Japão', list(self.EQUIPES))
        self.assertEqual(japao[0]['Usuario'],'Ana'); self.assertEqual(japao[0]['Pontos'],300); self.assertEqual(japao[0]['Variação'],0)

    def test_classificacao_de_equipes_soma_os_membros(self):
        geral = resultados_grupo.classificacao_ate(self.matriz, 'Canadá', list(self.EQUIPES))
        equipes = resultados_grupo.classificacao_equipes(geral, self.EQUIPES)
        self.assertEqual([(e['Equipe'],e['Pontos']) for e in equipes],[('Equipe A',850),('Equipe B',800),('Equipe C',10)])
        self.assertEqual([m['Usuario'] for m in equipes[0]['Membros']],['Bia','Ana'])
        texto = resultados_grupo.texto_classificacao_equipes('Canadá', equipes)
        self.assertIn('🥇 *Equipe A* — 850 pts\n      • Bia — 450 pts\n      • Ana — 400 pts',texto)
        self.assertIn('Total de equipes: 3',texto)

    def test_imagem_do_podio_com_e_sem_foto(self):
        from PIL import Image
        foto = io.BytesIO(); Image.new('RGB',(50,80),(200,50,50)).save(foto,'PNG')
        linhas = resultados_grupo.resultado_do_gp(self.matriz, self.palpites, 'Canadá', self.EQUIPES)
        pedidos = []
        def fotos(nome):
            pedidos.append(nome); return foto.getvalue() if nome=='Duda' else (b'nao e imagem' if nome=='Bia' else None)
        png = resultados_grupo.imagem_podio('Canadá', linhas, fotos, 5, 23, [], {'Usuario':'Duda','Pontos':450})
        imagem = Image.open(io.BytesIO(png))
        self.assertEqual((imagem.format,imagem.size),('PNG',(1080,1350)))
        self.assertEqual(pedidos,['Duda','Bia','Caio'])   # só os três do pódio; foto inválida vira iniciais


class SimuladorTest(unittest.TestCase):
    """Simulador da corrida (simulador.py): perfil, palpite de costume e acertos mínimos, sem Streamlit."""
    ORDEM = ['Japão','Miami','Canadá','Mônaco','Brasil']

    def linha(self, nome, gp, **campos):
        return {'Usuario': nome, 'GP': gp, 'Tipo': 'Corrida Principal', **dict.fromkeys(app.CAMPOS_PALPITE, ''), **campos}

    def test_palpite_tipico_mais_frequente_sem_repetir_e_recente_no_empate(self):
        historico = [('Japão', {'P1': 'Max Verstappen', 'P2': 'Lando Norris'}, {}),
                     ('Miami', {'P1': 'Max Verstappen', 'P2': 'Max Verstappen'}, {}),
                     ('Canadá', {'P1': 'Lando Norris', 'P2': 'Oscar Piastri', 'VoltaRapida': 'Lando Norris'}, {})]
        tipico = simulador.palpite_tipico(historico, ['P1', 'P2', 'VoltaRapida'])
        self.assertEqual(tipico['P1'], 'Max Verstappen')                 # 2 de 3
        self.assertEqual(tipico['P2'], 'Oscar Piastri')                  # Verstappen já usado; Norris e Piastri 1x cada: o mais recente
        self.assertEqual(tipico['VoltaRapida'], 'Lando Norris')          # especial pode repetir piloto das posições
        self.assertEqual(simulador.palpite_tipico([], ['P1']), {'P1': ''})

    def test_historico_so_usa_sessoes_homologadas(self):
        palpites = pd.DataFrame([self.linha('Ana', 'Miami', P1='Max Verstappen'), self.linha('Ana', 'Brasil', P1='Rafael Câmara'),
                                 self.linha('Ana', 'Japão', P1='Lando Norris'), self.linha('Beto', 'Miami', P1='George Russell')])
        gabaritos = pd.DataFrame([self.linha('-', 'Miami', P1='Max Verstappen'), self.linha('-', 'Japão', P1='Lando Norris')]).drop(columns='Usuario')
        historico = simulador.historico_apurado(palpites, gabaritos, 'Ana', 'Corrida Principal', self.ORDEM)
        self.assertEqual([gp for gp, _, _ in historico], ['Japão', 'Miami'])   # Brasil (aberta, sem gabarito) fica de fora
        self.assertEqual(len(simulador.historico_apurado(palpites, gabaritos, 'Ana', 'Corrida Principal', self.ORDEM, ultimos=1)), 1)
        self.assertEqual(simulador.historico_apurado(pd.DataFrame(), gabaritos, 'Ana', 'Corrida Principal', self.ORDEM), [])

    def test_perfil_mostra_inversoes_e_podio_fora_de_ordem(self):
        real = {'P1': 'Max Verstappen', 'P2': 'Lando Norris', 'P3': 'Oscar Piastri'}
        historico = [('Japão', {'P1': 'Lando Norris', 'P2': 'Max Verstappen', 'P3': 'Oscar Piastri'}, real),    # inverteu 1º e 2º
                     ('Miami', {'P1': 'Max Verstappen', 'P2': 'Lando Norris', 'P3': 'Oscar Piastri'}, real),    # pódio exato
                     ('Canadá', {'P1': 'George Russell', 'P2': 'Max Verstappen', 'P3': 'Lando Norris'}, real)]  # vencedor real em 2º
        p = simulador.perfil_corrida(historico)
        self.assertEqual((p['corridas'], p['acerto_vencedor'], p['inverteu_1_e_2'], p['vencedor_real_em_2']), (3, 1, 1, 2))
        self.assertEqual((p['podio_exato'], p['podio_fora_de_ordem']), (1, 1))
        self.assertEqual(p['favoritos_vitoria'][0], ('Lando Norris', 1))
        self.assertAlmostEqual(p['quase_acertos_por_corrida'], (2 + 0 + 2) / 3)
        pole = simulador.perfil_pole([('Japão', {'Pole': 'Max Verstappen'}, {'Pole': 'Max Verstappen'}), ('Miami', {'Pole': 'Max Verstappen'}, {'Pole': 'Lando Norris'})])
        self.assertEqual((pole['acertos'], pole['favoritos']), (1, [('Max Verstappen', 2)]))

    def test_acertos_minimos_e_texto(self):
        itens = app._itens_em_jogo(['Classificação Principal (Pole)', 'Corrida Principal'])
        self.assertEqual(simulador.acertos_minimos(190, itens), [('1º abandono', 200)])
        self.assertEqual([r for r, _ in simulador.acertos_minimos(400, itens)], ['1º abandono', '1º colocado', '2º colocado'])
        self.assertEqual(simulador.acertos_minimos(0, itens), [])
        self.assertIsNone(simulador.acertos_minimos(10**6, itens))
        self.assertEqual(app.texto_acertos(190, ['Corrida Principal']), '1º abandono (1 acerto)')
        self.assertIn('nem acertando tudo', app.texto_acertos(10**6, ['Corrida Principal']))

    def test_pontos_no_cenario_segue_o_regulamento(self):
        resultado = {**dict.fromkeys(app.CAMPOS_PALPITE, ''), 'P1': 'Max Verstappen', 'PrimeiroAbandono': 'Lance Stroll'}
        palpite = {**dict.fromkeys(app.CAMPOS_PALPITE, ''), 'P1': 'Max Verstappen', 'PrimeiroAbandono': 'Lance Stroll'}
        self.assertEqual(simulador.pontos_no_cenario(palpite, resultado, 'Corrida Principal', app.calcular_pontos_sessao), 350)
        self.assertEqual(simulador.pontos_no_cenario(palpite, dict.fromkeys(app.CAMPOS_PALPITE, ''), 'Corrida Principal', app.calcular_pontos_sessao), 0)


class EstatisticasTest(unittest.TestCase):
    def setUp(self):
        app.analisar_temporada.clear()
        app.simular_reta_final.clear()

    def test_tetos_e_gp_parcial(self):
        self.assertEqual(app.MAX_PONTOS_SESSAO['Corrida Principal'],1670)
        with patch.object(app,'lista_gps',['Brasil','China']):
            vazio=app.calendario_temporada(pd.DataFrame())
            self.assertEqual(vazio['Pontos disponíveis'].tolist(),[1770,2230])
            parcial=app.calendario_temporada(pd.DataFrame([{'GP':'Brasil','Tipo':'Classificação Principal (Pole)'}]))
            self.assertEqual(parcial['Pontos disponíveis'].tolist(),[1670,2230])
            self.assertEqual(parcial['Status'].tolist(),['Parcial','Não apurado'])

    def test_apenas_sessoes_esperadas_fecham_gp(self):
        g=pd.DataFrame([{'GP':'China','Tipo':t} for t in app.SESSOES[:2]])
        with patch.object(app,'lista_gps',['China']):
            cal=app.calendario_temporada(g)
            self.assertEqual(cal.iloc[0]['Status'],'Parcial')
            self.assertEqual(cal.iloc[0]['Pontos disponíveis'],460)
            g=pd.DataFrame([{'GP':'China','Tipo':t} for t in app.SESSOES])
            self.assertEqual(app.calendario_temporada(g).iloc[0]['Pontos disponíveis'],0)

    def test_pontos_totais_iguais_a_rotina_original(self):
        p=pd.DataFrame([{'Usuario':'Rodolfo Brandão','GP':'Brasil','Tipo':'Corrida Principal',
                        **dict.fromkeys(app.CAMPOS_PALPITE,'Piloto')},
                        {'Usuario':'George Fleury','GP':'Brasil','Tipo':'Corrida Principal',
                        **dict.fromkeys(app.CAMPOS_PALPITE,'Outro')}])
        g=pd.DataFrame([{'GP':'Brasil','Tipo':'Corrida Principal',**dict.fromkeys(app.CAMPOS_PALPITE,'Piloto')}])
        resultado=app.analisar_temporada(p,g)
        original=app.processar_resultados(p,g).groupby('Usuario')['Pontos'].sum()
        novo=resultado['tabela'].set_index('Usuario')['Pontos']
        for nome,pontos in original.items():self.assertEqual(novo[nome],pontos)
        self.assertEqual(resultado['completos'],[])
        self.assertTrue((resultado['tabela']['Média / GP completo']==0).all())
        self.assertTrue((resultado['tabela']['Variação na última etapa']==0).all())

    def test_medias_incluem_ausencia_e_excluem_gp_parcial(self):
        g=pd.DataFrame([{'GP':gp,'Tipo':t,'Pole':'A','P1':'A'} for gp in ['Austrália','Japão'] for t in app.SESSOES[:2]]+
                       [{'GP':'Brasil','Tipo':app.SESSOES[0],'Pole':'A'}])
        p=pd.DataFrame([{'Usuario':'Rodolfo Brandão','GP':'Austrália','Tipo':app.SESSOES[0],'Pole':'A'},
                        {'Usuario':'Rodolfo Brandão','GP':'Brasil','Tipo':app.SESSOES[0],'Pole':'A'}])
        a=app.analisar_temporada(p,g)
        r=a['tabela'].set_index('Usuario').loc['Rodolfo Brandão']
        self.assertEqual(r['Pontos'],200)
        self.assertEqual(r['Média / GP completo'],50)
        self.assertEqual(r['Últimos 3 / GP'],50)
        self.assertEqual(r['Vitórias em GPs'],1)

    def test_precisao_nao_pontua_nan_nem_omite_brancos(self):
        p=pd.DataFrame([{'Usuario':'A','GP':'Brasil','Tipo':'Corrida Principal','P1':'X','P2':'','P3':float('nan')}])
        g=pd.DataFrame([{'GP':'Brasil','Tipo':'Corrida Principal','P1':'X','P2':'Y','P3':float('nan')}])
        r=app._contar_acertos(p,g,['A']).loc['A']
        self.assertEqual(r['Campos avaliados'],2)
        self.assertEqual(r['Acertos'],1)
        self.assertEqual(r['Precisão (%)'],50)

    def test_empates_dividem_credito_de_lideranca(self):
        calendario=pd.DataFrame({'Pendentes':[[]]})
        a=app.simular_reta_final(pd.DataFrame(),pd.DataFrame(),calendario,['A','B'],[100,100])
        self.assertEqual(a['Liderança simulada (%)'].tolist(),[50,50])
        b=app.simular_reta_final(pd.DataFrame(),pd.DataFrame(),calendario,['A','B'],[101,100])
        self.assertEqual(b['Liderança simulada (%)'].tolist(),[100,0])

    def test_simulacao_deterministica_soma_100_e_respeita_teto(self):
        sessoes=pd.DataFrame([{'Usuario':u,'GP':gp,'Tipo':app.SESSOES[0],'Pontos':p}
            for gp,vs in [('Austrália',[100,0]),('Japão',[0,100])] for u,p in zip(['A','B'],vs)])
        g=pd.DataFrame([{'GP':gp,'Tipo':app.SESSOES[0]} for gp in ['Austrália','Japão']])
        cal=pd.DataFrame({'Pendentes':[[app.SESSOES[0]]]})
        args=(sessoes,g,cal,['A','B'],[20,10])
        a=app.simular_reta_final(*args)
        app.simular_reta_final.clear()
        b=app.simular_reta_final(*args)
        pd.testing.assert_frame_equal(a,b)
        self.assertAlmostEqual(a['Liderança simulada (%)'].sum(),100)
        self.assertTrue((a['Faixa superior (P90)']<=[120,110]).all())

    def test_sem_historico_nao_inventa_chance(self):
        cal=pd.DataFrame({'Pendentes':[['Corrida Sprint']]})
        self.assertIsNone(app.simular_reta_final(pd.DataFrame(),pd.DataFrame(),cal,['A'],[0]))

    def test_limite_matematico_distingue_empate(self):
        self.assertEqual(app.situacao_titulo(100,300,199),'Sem alcance matemático')
        self.assertEqual(app.situacao_titulo(100,300,200),'Pode alcançar empate')
        self.assertEqual(app.situacao_titulo(100,300,201),'Pode alcançar a liderança')


class ConfiguracaoEGridTest(unittest.TestCase):
    def test_variavel_de_ambiente_tem_prioridade(self):
        with patch.dict(os.environ,{'F1_TESTE_CONFIG':'ambiente'}), \
             patch.object(app,'_tem_arquivo_secrets') as verificar, \
             patch.object(app.st,'secrets',{'F1_TESTE_CONFIG':'arquivo'}):
            self.assertEqual(app.configuracao('F1_TESTE_CONFIG'),'ambiente')
            verificar.assert_not_called()

    def test_arquivo_ausente_nao_consulta_st_secrets(self):
        with patch.object(app,'_tem_arquivo_secrets',return_value=False), \
             patch.object(app.st,'secrets') as secretos:
            secretos.get.side_effect=AssertionError('Não deve consultar secrets ausentes')
            self.assertEqual(app.configuracao('F1_TESTE_AUSENTE','padrao'),'padrao')
            secretos.get.assert_not_called()

    def test_arquivo_existente_continua_funcionando(self):
        with patch.object(app,'_tem_arquivo_secrets',return_value=True), \
             patch.object(app.st,'secrets',{'F1_TESTE_ARQUIVO':'valor-local'}):
            self.assertEqual(app.configuracao('F1_TESTE_ARQUIVO'),'valor-local')

    def test_localizacao_customizada_de_secrets(self):
        with tempfile.TemporaryDirectory() as diretorio:
            caminho=Path(diretorio)/'config-teste.toml'
            caminho.write_text('F1_TESTE_CONFIG = "teste"')
            with patch.object(app.st,'get_option',return_value=[str(caminho)]):
                self.assertTrue(app._tem_arquivo_secrets())
            with patch.object(app.st,'get_option',return_value=[str(Path(diretorio)/'ausente.toml')]):
                self.assertFalse(app._tem_arquivo_secrets())

    def test_streamlit_antigo_sem_secrets_files(self):
        with patch.object(app.st,'get_option',side_effect=RuntimeError('Opção não disponível')), \
             patch('pathlib.Path.exists',return_value=False):
            self.assertFalse(app._tem_arquivo_secrets())

    def test_palpitar_lista_pilotos_por_equipe_sem_perder_ninguem(self):
        opcoes = app.opcoes_pilotos()
        self.assertEqual(opcoes[:7],['','Kimi Antonelli','George Russell','Lewis Hamilton','Charles Leclerc','Max Verstappen','Isack Hadjar'])
        self.assertEqual(opcoes[-1],'Nenhum / Outro')
        # Mesmo conjunto de pilotos da lista original, só em outra ordem (Ocon fora por estar inativo).
        self.assertEqual(sorted(opcoes),sorted(p for p in app.pilotos if p not in app.PILOTOS_INATIVOS))
        self.assertEqual(len(app.PILOTOS_POR_EQUIPE),len(set(app.PILOTOS_POR_EQUIPE)))
        # Ocon já salvo aparece no próprio lugar, junto da Haas.
        com_ocon = app.opcoes_pilotos('Esteban Ocon')
        self.assertEqual(com_ocon[com_ocon.index('Oliver Bearman')+1],'Esteban Ocon')
        # Telas do organizador continuam na ordem original.
        self.assertEqual(app.opcoes_pilotos(historico=True),app.pilotos)

    def test_ryo_haas_e_ocons_antigos_preservados(self):
        self.assertIn('Ryo Hirakawa',app.opcoes_pilotos())
        self.assertEqual(app.EQUIPES_PILOTOS['Ryo Hirakawa'],'Haas')
        self.assertEqual(app.rotulo_piloto('Kimi Antonelli'),'Kimi Antonelli · Mercedes')
        self.assertEqual(app.rotulo_piloto('Esteban Ocon'),'Esteban Ocon · histórico / palpite anterior')
        self.assertEqual((app.rotulo_piloto(''),app.rotulo_piloto('Nenhum / Outro')),('','Nenhum / Outro'))
        # Todo piloto da lista do Palpitar tem equipe.
        self.assertTrue(all(p in app.EQUIPES_PILOTOS for p in app.PILOTOS_POR_EQUIPE if p not in ('','Nenhum / Outro')))
        self.assertNotIn('Esteban Ocon',app.opcoes_pilotos())
        self.assertIn('Esteban Ocon',app.opcoes_pilotos(historico=True))
        self.assertIn('Esteban Ocon',app.opcoes_pilotos('Esteban Ocon'))
        self.assertGreater(app.index_piloto('Esteban Ocon'),0)
        self.assertEqual(app.calcular_pontos_sessao({'Tipo':app.SESSOES[0],'Pole':'Ryo Hirakawa'}, {'Pole':'Ryo Hirakawa'}),100)

    def test_logo_fornecida_incorporada_e_leve(self):
        from PIL import Image
        import base64
        self.assertTrue(app.LOGO_GRUPO_PADRAO.startswith('data:image/webp;base64,'))
        imagem=base64.b64decode(app.LOGO_GRUPO_PADRAO.split(',',1)[1])
        self.assertLess(len(imagem),100000)
        self.assertEqual(Image.open(io.BytesIO(imagem)).size,(680,490))
        with patch.object(app,'configuracao',return_value=''):
            self.assertEqual(app.logo_grupo(),app.LOGO_GRUPO_PADRAO)

    def test_banner_inicial_exibe_logo(self):
        with patch.object(app.st,'markdown') as renderizar:
            app.hero('Teste','Descrição')
            html=renderizar.call_args.args[0]
            self.assertIn('class="hero-logo"',html)
            self.assertIn('Palpites F1 — desde 2014',html)
            self.assertIn(app.LOGO_GRUPO_PADRAO,html)

    def test_pagina_sem_arquivo_secrets_nao_exibe_erro(self):
        pagina=AppTest.from_string('import runpy\nrunpy.run_path('+repr(str(ROOT/'app.py'))+',run_name="__main__")\n')
        with patch.object(app.urllib.request,'urlopen',side_effect=app.urllib.error.HTTPError('https://teste.invalid',404,'Ausente',None,None)):
            pagina.run()
        self.assertEqual(len(pagina.exception),0,str(pagina.exception))
        self.assertFalse(any('No secrets' in x.value for x in pagina.error))


class MapaUltrapassagensTest(unittest.TestCase):
    def tabela(self):
        return pd.DataFrame({'Usuario':['A','B','Você','D'],'Pontos':[1000,900,800,750]})

    def test_ultrapassagem_e_perda_no_mesmo_cenario(self):
        tabela=self.tabela();copia=tabela.copy(deep=True)
        pontos={'A':20,'B':0,'Você':150,'D':300}
        mapa=app.calcular_mapa_ultrapassagens(tabela,'Você',pontos,1770).set_index('Usuario')
        self.assertEqual(mapa.loc['B','Duelo'],'Ultrapassa')
        self.assertEqual(mapa.loc['D','Duelo'],'É ultrapassado')
        self.assertEqual(mapa.loc['Você','Posição no cenário'],3)
        self.assertEqual(mapa.loc['Você','Variação'],0)
        self.assertEqual(mapa.loc['Você','Total no cenário'],950)
        pd.testing.assert_frame_equal(tabela,copia)
        self.assertEqual(pontos,{'A':20,'B':0,'Você':150,'D':300})

    def test_empate_nao_e_contado_como_ultrapassagem(self):
        mapa=app.calcular_mapa_ultrapassagens(self.tabela(),'Você',{'Você':100},1770).set_index('Usuario')
        self.assertEqual(mapa.loc['B','Duelo'],'Empata')
        self.assertEqual(mapa.loc['Você','Posição no cenário'],2)
        self.assertEqual(mapa.loc['B','Posição no cenário'],2)
        self.assertEqual((mapa['Duelo']=='Ultrapassa').sum(),0)

    def test_desempates_sao_classificados_separadamente(self):
        t=pd.DataFrame({'Usuario':['A','Você'],'Pontos':[100,100]})
        a=app.calcular_mapa_ultrapassagens(t,'Você',{'Você':5},100).set_index('Usuario')
        b=app.calcular_mapa_ultrapassagens(t,'Você',{'A':5},100).set_index('Usuario')
        self.assertEqual(a.loc['A','Duelo'],'Desempata a seu favor')
        self.assertEqual(b.loc['A','Duelo'],'Desempata contra você')

    def test_metas_de_podio_e_lideranca_consideram_o_rival(self):
        t=pd.DataFrame({'Usuario':['A','B','C','Você','E'],'Pontos':[1000,900,800,700,600]})
        pontos={'A':100,'B':50,'C':0,'Você':0,'E':0}
        mapa=app.calcular_mapa_ultrapassagens(t,'Você',pontos,300)
        metas={m['Título']:m for m in app.metas_mapa_ultrapassagens(mapa,'Você',300)}
        self.assertEqual(metas['Próximo rival']['Rival'],'C')
        self.assertEqual(metas['Missão pódio']['Para alcançar'],100)
        self.assertEqual(metas['Missão pódio']['Para passar'],105)
        self.assertTrue(metas['Missão pódio']['Ao alcance'])
        self.assertEqual(metas['Missão liderança']['Para alcançar'],400)
        self.assertEqual(metas['Missão liderança']['Para passar'],405)
        self.assertFalse(metas['Missão liderança']['Ao alcance'])
        for chave,limite in [('Para alcançar',3),('Para passar',3)]:
            cenario={**pontos,'Você':metas['Missão pódio'][chave]}
            r=app.calcular_mapa_ultrapassagens(t,'Você',cenario,300).set_index('Usuario')
            self.assertLessEqual(r.loc['Você','Posição no cenário'],limite)

    def test_pontos_fora_do_teto_ou_invalidos_sao_recusados(self):
        for valor in (-5,1775,float('nan'),float('inf')):
            with self.assertRaises(ValueError):
                app.calcular_mapa_ultrapassagens(self.tabela(),'Você',{'Você':valor},1770)
        with self.assertRaises(ValueError):
            app.calcular_mapa_ultrapassagens(self.tabela(),'Ausente',{},1770)
        with self.assertRaises(ValueError):
            app.calcular_mapa_ultrapassagens(pd.concat([self.tabela(),self.tabela()]),'Você',{},1770)

    def test_mais_pontos_nao_pioram_posicao_com_rivais_fixos(self):
        posicoes=[]
        for pontos in range(0,1001,100):
            r=app.calcular_mapa_ultrapassagens(self.tabela(),'Você',{'Você':pontos,'A':300,'B':100,'D':200},1770)
            posicoes.append(r.set_index('Usuario').loc['Você','Posição no cenário'])
        self.assertEqual(posicoes,sorted(posicoes,reverse=True))

    def test_referencia_exclui_sessoes_ja_homologadas_no_gp(self):
        tipo_pole,tipo_corrida=app.SESSOES[:2]
        def registro(gp,tipo,usuario=None):
            r={'GP':gp,'Tipo':tipo,**dict.fromkeys(app.CAMPOS_PALPITE,''),'Pole':'X','P1':'X'}
            if usuario:r['Usuario']=usuario
            return r
        g=pd.DataFrame([registro('Austrália',tipo_pole),registro('Austrália',tipo_corrida),registro('Japão',tipo_pole)])
        p=pd.DataFrame([registro('Austrália',tipo_pole,'Rodolfo Brandão'),registro('Austrália',tipo_corrida,'Rodolfo Brandão'),registro('Japão',tipo_pole,'Rodolfo Brandão')])
        analise=app.analisar_temporada(p,g)
        referencia,faltantes=app.referencia_pontos_mapa(analise,'Japão')
        self.assertEqual(referencia['Rodolfo Brandão'],150)
        self.assertEqual(faltantes,())
        self.assertEqual(analise['calendario'].set_index('GP').loc['Japão','Pontos disponíveis'],1670)

    def test_proxima_etapa_prefere_parcial_atual_a_pendencia_antiga(self):
        calendario=pd.DataFrame({'GP':['Austrália','China','Japão','Brasil'],'Pontos disponíveis':[100,0,1670,1770]})
        analise={'calendario':calendario,'matriz':pd.DataFrame(index=['Austrália','China','Japão'])}
        self.assertEqual(app.gp_sugerido_mapa(analise),'Japão')
        calendario.loc[2,'Pontos disponíveis']=0
        self.assertEqual(app.gp_sugerido_mapa(analise),'Brasil')
        calendario['Pontos disponíveis']=0
        self.assertIsNone(app.gp_sugerido_mapa(analise))

    def test_proxima_missao_avanca_quando_voce_passa_um_rival(self):
        t=self.tabela()
        inicial=app.calcular_mapa_ultrapassagens(t,'Você',{'Você':0,'A':20,'B':0,'D':0},1770)
        depois=app.calcular_mapa_ultrapassagens(t,'Você',{'Você':150,'A':20,'B':0,'D':0},1770)
        self.assertEqual(app.metas_mapa_ultrapassagens(inicial,'Você',1770)[0]['Rival'],'B')
        self.assertEqual(app.metas_mapa_ultrapassagens(depois,'Você',1770)[0]['Rival'],'A')

    def test_limiar_usa_o_proximo_multiplo_de_cinco(self):
        self.assertEqual(app._limiar_pontos(903,800),105)
        self.assertEqual(app._limiar_pontos(900,800,True),105)
        self.assertEqual(app._limiar_pontos(790,800,True),0)


class FotosAdministradasTest(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        self.imagem=io.BytesIO()
        Image.new('RGB',(1000,700),'red').save(self.imagem,format='PNG')
        self.conteudo=self.imagem.getvalue()
        app.carregar_fotos_personalizadas.clear()

    def tearDown(self):
        app.carregar_fotos_personalizadas.clear()

    def test_otimiza_foto_e_limita_dimensoes(self):
        import base64
        from PIL import Image
        uri=app.preparar_foto(self.conteudo)
        self.assertTrue(uri.startswith('data:image/jpeg;base64,'))
        with Image.open(io.BytesIO(base64.b64decode(uri.split(',')[1]))) as img:
            self.assertEqual(img.format,'JPEG')
            self.assertEqual(img.size,(640,448))
            self.assertFalse(img.getexif())

    def test_rejeita_arquivo_invalido_grande_ou_formato_nao_permitido(self):
        from PIL import Image
        gif=io.BytesIO();Image.new('RGB',(10,10)).save(gif,format='GIF')
        for conteudo in (b'',b'isto nao e imagem',b'x'*(app.MAX_UPLOAD_FOTO+1),gif.getvalue()):
            with self.assertRaises(ValueError):app.preparar_foto(conteudo)
        grande=io.BytesIO();Image.new('RGB',(4001,4000)).save(grande,format='PNG')
        with self.assertRaises(ValueError):app.preparar_foto(grande.getvalue())

    def test_png_transparente_vira_jpeg(self):
        from PIL import Image
        png=io.BytesIO();Image.new('RGBA',(30,30),(0,0,0,0)).save(png,format='PNG')
        self.assertTrue(app.preparar_foto(png.getvalue()).startswith('data:image/jpeg;base64,'))

    def test_grava_so_cadastro_de_fotos_preservando_outros(self):
        uri=app.preparar_foto(self.conteudo)
        atual=pd.DataFrame([{'Categoria':'Palpiteiros','Nome':'Rodolfo Brandão','Imagem':'antiga','Atualizado_em':'antes'},
                            {'Categoria':'Pilotos','Nome':'Ryo Hirakawa','Imagem':'outra','Atualizado_em':'antes'}])
        def atualizar(arquivo,transformar,mensagem):
            self.assertEqual(arquivo,app.ARQUIVO_FOTOS)
            novo,_=transformar(atual)
            self.assertEqual(len(novo),2)
            self.assertEqual(novo.iloc[0]['Imagem'],'outra')
            self.assertEqual(novo.iloc[1]['Imagem'],uri)
            return True,None
        with patch.object(app,'_atualizar_csv',side_effect=atualizar),patch.object(app,'guardar_dados') as dados,patch.object(app,'_enviar_email_brevo') as email:
            self.assertTrue(app.salvar_foto_administrada('Palpiteiros','Rodolfo Brandão',self.conteudo))
            dados.assert_not_called();email.assert_not_called()

    def test_imagem_de_equipe_grava_e_aparece_com_o_nome_da_fonte_f1(self):
        uri=app.preparar_foto(self.conteudo)
        atual=pd.DataFrame(columns=app.COLUNAS_FOTOS)
        with patch.object(app,'_ler_dados_remotos',return_value=(atual,'sha')),patch.object(app,'_escrever_csv',return_value=True) as escrever:
            app.salvar_foto_administrada('Equipes','Racing Bulls',self.conteudo)
            df=escrever.call_args.args[1]
            self.assertEqual(df[['Categoria','Nome']].values.tolist(),[['Equipes','Racing Bulls']])
        with self.assertRaises(ValueError):app.salvar_foto_administrada('Equipes','Equipe inventada',self.conteudo)
        self.assertEqual(app.nomes_galeria('Equipes')[:3],['Mercedes','Ferrari','Red Bull'])
        # A fonte da F1 escreve "RB F1 Team", "Sauber", "Alpine F1 Team": todos encontram a imagem cadastrada.
        fotos={('Equipes',app.chave_nome_foto('Racing Bulls')):uri,('Equipes',app.chave_nome_foto('Audi')):uri,
               ('Equipes',app.chave_nome_foto('Alpine')):uri}
        with patch.object(app,'carregar_fotos_personalizadas',return_value=fotos):
            for nome_fonte in ('RB F1 Team','Sauber','Alpine F1 Team'):
                self.assertIn('class="f1-team-logo"',app.simbolo_equipe_f1(nome_fonte,'ffffff'))
            self.assertIn('class="f1-team-mini"',app.marca_equipe_f1('RB F1 Team','ffffff'))
            # Sem imagem: continua o losango na cor da equipe.
            self.assertIn('◈',app.simbolo_equipe_f1('Ferrari','e80020'))
            self.assertIn('f1-team-dot',app.marca_equipe_f1('Ferrari','e80020'))
            html=[]
            with patch.object(app.st,'markdown',side_effect=lambda t,**k:html.append(t)),patch.object(app.st,'dataframe'):
                app.tabela_equipes_f1([{'Posição':1,'Equipe':'RB F1 Team','Pontos':116,'Vitórias':0,'Nacionalidade':'Italian','Cor':'6692ff'},
                                       {'Posição':2,'Equipe':'Ferrari','Pontos':100,'Vitórias':2,'Nacionalidade':'Italian','Cor':'e80020'}])
            self.assertIn('f1-team-logo',html[0]); self.assertIn('◈',html[0])

    def test_restaurar_remove_apenas_foto_da_pessoa(self):
        atual=pd.DataFrame([{'Categoria':'Palpiteiros','Nome':'Rodolfo Brandão','Imagem':'foto','Atualizado_em':''},
                            {'Categoria':'Palpiteiros','Nome':'George Fleury','Imagem':'outra','Atualizado_em':''}])
        with patch.object(app,'_ler_dados_remotos',return_value=(atual,'sha')),patch.object(app,'_escrever_csv',return_value=True) as escrever:
            app.salvar_foto_administrada('Palpiteiros','Rodolfo Brandão')
            df=escrever.call_args.args[1]
            self.assertEqual(df['Nome'].tolist(),['George Fleury'])

    def test_conflito_rele_e_preserva_foto_de_outro_admin(self):
        primeira=pd.DataFrame(columns=app.COLUNAS_FOTOS)
        segunda=pd.DataFrame([{'Categoria':'Pilotos','Nome':'Lewis Hamilton','Imagem':'outra','Atualizado_em':''}])
        with patch.object(app,'_ler_dados_remotos',side_effect=[(primeira,'a'),(segunda,'b')]),patch.object(app,'_escrever_csv',side_effect=[HTTPError('teste',409,'conflito',None,None),True]) as escrever:
            app.salvar_foto_administrada('Pilotos','Ryo Hirakawa',self.conteudo)
            df=escrever.call_args.args[1]
            self.assertEqual(set(df['Nome']),{'Lewis Hamilton','Ryo Hirakawa'})
            self.assertEqual(escrever.call_args.args[2],'b')

    def test_falha_de_leitura_nao_sobrescreve_cadastro(self):
        with patch.object(app,'_ler_dados_remotos',side_effect=HTTPError('teste',403,'negado',None,None)),patch.object(app,'_escrever_csv') as escrever:
            with self.assertRaises(HTTPError):app.salvar_foto_administrada('Pilotos','Ryo Hirakawa',self.conteudo)
            escrever.assert_not_called()

    def test_nomes_invalidos_e_csv_invalido_nao_gravam(self):
        with patch.object(app,'_atualizar_csv') as salvar:
            with self.assertRaises(ValueError):app.salvar_foto_administrada('Outros','Ryo Hirakawa',self.conteudo)
            with self.assertRaises(ValueError):app.salvar_foto_administrada('Pilotos','Nao cadastrado',self.conteudo)
            salvar.assert_not_called()
        with patch.object(app,'_ler_dados_remotos',return_value=(pd.DataFrame([{'coluna':'invalida'}]),'sha')),patch.object(app,'_escrever_csv') as escrever:
            with self.assertRaises(ValueError):app.salvar_foto_administrada('Pilotos','Ryo Hirakawa',self.conteudo)
            escrever.assert_not_called()

    def test_carrega_fotos_e_rejeita_links_arbitrarios(self):
        uri=app.preparar_foto(self.conteudo)
        df=pd.DataFrame([{'Categoria':'Pilotos','Nome':'Alex Albon','Imagem':uri,'Atualizado_em':''},
                         {'Categoria':'Pilotos','Nome':'Ryo Hirakawa','Imagem':'javascript:alert(1)','Atualizado_em':''}])
        with patch.object(app,'ler_dados',return_value=(df,'sha')) as ler:
            self.assertEqual(app.foto_personalizada('Pilotos','Alexander Albon'),uri)
            self.assertEqual(app.foto_personalizada('Pilotos','Ryo Hirakawa'),'')
            self.assertTrue(all(c.args==(app.ARQUIVO_FOTOS,) for c in ler.call_args_list))

    def test_falha_no_cadastro_mantem_fotos_padrao(self):
        with patch.object(app,'ler_dados',side_effect=app.urllib.error.URLError('offline')):
            self.assertEqual(app.foto_participante('Rodolfo Brandão'),app.FOTOS_PARTICIPANTES['Rodolfo Brandão'])

    def test_foto_personalizada_tem_prioridade_em_todas_as_telas(self):
        uri=app.preparar_foto(self.conteudo)
        fotos={('Palpiteiros',app.chave_nome_foto('Rodolfo Brandão')):uri,('Pilotos',app.chave_nome_foto('Alex Albon')):uri,('Pilotos',app.chave_nome_foto('Ryo Hirakawa')):uri}
        with patch.object(app,'carregar_fotos_personalizadas',return_value=fotos),patch.object(app.st,'image') as img:
            self.assertEqual(app.foto_participante('Rodolfo Brandão'),uri)
            self.assertIn(uri,app.avatar_html('Rodolfo Brandão'))
            app.exibir_foto_piloto('Ryo Hirakawa');img.assert_called_once_with(uri,width=64)
            html=app.avatar_piloto_f1({'Piloto':'Alexander Albon','Código':'ALB'},{'ALB':{'foto':'https://media.formula1.com/antiga.png'}})
            self.assertIn(uri,html)
            self.assertNotIn('antiga.png',html)

    def test_cadastro_grande_le_blob_pelo_mesmo_sha(self):
        import base64
        sha='a'*40
        csv='Categoria,Nome,Imagem,Atualizado_em\nPilotos,Ryo Hirakawa,foto,agora\n'
        meta={'sha':sha,'encoding':'none','content':''}
        blob={'sha':sha,'encoding':'base64','content':base64.b64encode(csv.encode()).decode()}
        respostas=[]
        for dados in (meta,blob):
            r=MagicMock();r.__enter__.return_value.read.return_value=json.dumps(dados).encode();respostas.append(r)
        with patch.object(app.urllib.request,'urlopen',side_effect=respostas) as rede:
            df,versao=app._ler_dados_remotos(app.ARQUIVO_FOTOS)
            self.assertEqual(versao,sha)
            self.assertEqual(df.iloc[0]['Nome'],'Ryo Hirakawa')
            self.assertTrue(rede.call_args.args[0].full_url.endswith('/git/blobs/'+sha))

    def test_callback_somente_salva_com_admin_e_arquivo(self):
        estado={'participante':'Rodolfo Brandão','admin_liberado':'Rodolfo Brandão','arquivo':io.BytesIO(self.conteudo)}
        with patch.object(app.st,'session_state',estado),patch.object(app,'_cookie_lembrete',return_value=None), \
             patch.object(app,'salvar_foto_administrada',return_value=True) as salvar:
            app.acao_foto_admin('Pilotos','Ryo Hirakawa','arquivo')
            salvar.assert_called_once_with('Pilotos','Ryo Hirakawa',self.conteudo)
            self.assertEqual(estado['aviso_foto'][0],'success')
            estado['participante']='Maikon Miranda';estado['admin_liberado']='Maikon Miranda';salvar.reset_mock()   # não é administrador
            app.acao_foto_admin('Pilotos','Ryo Hirakawa','arquivo')
            salvar.assert_not_called();self.assertEqual(estado['aviso_foto'][0],'error')
            estado['participante']='Fabrício Abe';estado.pop('admin_liberado');salvar.reset_mock()   # administrador sem a senha
            app.acao_foto_admin('Pilotos','Ryo Hirakawa','arquivo')
            salvar.assert_not_called();self.assertEqual(estado['aviso_foto'][0],'error')
            estado['admin_liberado']='Fabrício Abe';estado.pop('arquivo')
            app.acao_foto_admin('Pilotos','Ryo Hirakawa','arquivo')
            salvar.assert_not_called();self.assertEqual(estado['aviso_foto'][0],'warning')

    def test_callback_informa_falha_sem_confirmacao_falsa(self):
        estado={'participante':'Rodolfo Brandão','admin_liberado':'Rodolfo Brandão','arquivo':io.BytesIO(self.conteudo)}
        with patch.object(app.st,'session_state',estado),patch.object(app,'salvar_foto_administrada',side_effect=OSError('offline')):
            app.acao_foto_admin('Pilotos','Ryo Hirakawa','arquivo')
            self.assertEqual(estado['aviso_foto'][0],'error')
            self.assertNotIn('atualizada',estado['aviso_foto'][1])

    def test_sem_token_usa_padrao_sem_consultar_repositorio(self):
        with patch.object(app,'GITHUB_TOKEN',None),patch.object(app,'ler_dados') as ler:
            self.assertEqual(app.carregar_fotos_personalizadas(),{})
            ler.assert_not_called()


class AgendaHorariosTest(unittest.TestCase):
    def evento(self,gp):
        return next(e for e in app.AGENDA_F1_2026 if e['GP']==gp)

    def test_horarios_brasil_conferidos_na_f1(self):
        horarios=app.horarios_brasilia(self.evento('Brasil'))
        self.assertEqual([(r['Sessao'],r['Inicio'].strftime('%d/%m %H:%M')) for r in horarios],
                         [('Treino Livre 1','06/11 12:30'),('Treino Livre 2','06/11 16:00'),
                          ('Treino Livre 3','07/11 11:30'),('Classificação','07/11 15:00'),('Corrida','08/11 14:00')])
        self.assertTrue(all(r['Inicio'].tzinfo is not None for r in horarios))

    def test_las_vegas_converte_data_da_madrugada(self):
        horarios=app.horarios_brasilia(self.evento('Las Vegas'))
        self.assertEqual([r['Inicio'].strftime('%d/%m %H:%M') for r in horarios],
                         ['19/11 21:30','20/11 01:00','20/11 21:30','21/11 01:00','22/11 01:00'])

    def test_catar_e_abu_dhabi_em_brasilia(self):
        catar=app.horarios_brasilia(self.evento('Catar'))
        abu=app.horarios_brasilia(self.evento('Abu Dhabi'))
        self.assertEqual([r['Inicio'].strftime('%H:%M') for r in catar],['10:30','14:00','11:30','15:00','13:00'])
        self.assertEqual([r['Inicio'].strftime('%H:%M') for r in abu],['06:30','10:00','07:30','11:00','10:00'])

    def test_evento_permanece_no_dia_da_corrida_e_depois_avanca(self):
        from datetime import datetime
        for agora,gp in [(datetime(2026,11,3,12),'Brasil'),(datetime(2026,11,8,23,59),'Brasil'),
                         (datetime(2026,11,9,0),'Las Vegas'),(datetime(2026,11,23,0),'Catar'),
                         (datetime(2026,11,30,0),'Abu Dhabi')]:
            self.assertEqual(app.proxima_corrida_agenda(agora)['GP'],gp)
        self.assertIsNone(app.proxima_corrida_agenda(datetime(2026,12,7)))

    def test_virada_de_dia_considera_brasilia_e_nao_utc(self):
        from datetime import datetime,timezone
        self.assertEqual(app.proxima_corrida_agenda(datetime(2026,11,9,1,tzinfo=timezone.utc))['GP'],'Brasil')
        self.assertEqual(app.proxima_corrida_agenda(datetime(2026,11,9,3,tzinfo=timezone.utc))['GP'],'Las Vegas')

    def test_contagem_sem_valores_negativos(self):
        from datetime import datetime
        c=app.contagem_largada(self.evento('Brasil'),datetime(2026,11,3,14))
        self.assertEqual(c,{'Dias':5,'Horas':0,'Minutos':0,'Iniciada':False})
        c=app.contagem_largada(self.evento('Brasil'),datetime(2026,11,8,14,1))
        self.assertEqual(c,{'Dias':0,'Horas':0,'Minutos':0,'Iniciada':True})

    def test_cartao_nao_faz_requisicoes_e_indica_fonte_e_conferencia(self):
        from datetime import datetime
        with patch.object(app.urllib.request,'urlopen') as rede:
            html=app.html_cartao_horarios(datetime(2026,11,3,14))
            rede.assert_not_called()
        self.assertIn('HORÁRIOS DAS SESSÕES · BRASÍLIA',html)
        self.assertIn('Formula1.com',html)
        self.assertIn('Conferido em 04/11/2026',html)
        self.assertIn('A seguir',html)
        self.assertIn('08 de novembro de 2026',html)

    def test_agenda_concluida_exibe_aviso_sem_corrida_antiga(self):
        from datetime import datetime
        html=app.html_cartao_horarios(datetime(2026,12,7))
        self.assertIn('Agenda de horários de 2026 concluída',html)
        self.assertNotIn('PRÓXIMA CORRIDA',html)
        self.assertIsNone(app.proxima_corrida_agenda(datetime(2026,11,3),agenda=[]))

    def test_homologacao_principal_avanca_cartao_com_horarios_e_contagem(self):
        instante=app.datetime(2026,11,4,12)
        gabaritos=pd.DataFrame([{'GP':'Brasil','Tipo':'Corrida Principal'}])
        evento=app.proxima_corrida_agenda(instante,gabaritos=gabaritos)
        self.assertEqual(evento['GP'],'Las Vegas')
        html=app.html_cartao_horarios(instante,gabaritos=gabaritos)
        self.assertIn('GP de Las Vegas',html)
        self.assertNotIn('GP do Brasil',html)
        self.assertIn('Las Vegas Strip Circuit',html)
        self.assertIn('22/11 <b>01:00</b>',html)
        self.assertIn('21/11 <b>01:00</b>',html)
        self.assertIn('>17</strong>',html)

    def test_pole_e_sprint_nao_avancam_cartao(self):
        gabaritos=pd.DataFrame([{'GP':'Brasil','Tipo':t} for t in app.SESSOES if t!='Corrida Principal'])
        self.assertEqual(app.proxima_corrida_agenda(app.datetime(2026,11,4),gabaritos=gabaritos)['GP'],'Brasil')

    def test_varios_gps_homologados_e_agenda_encerrada(self):
        gabaritos=pd.DataFrame([{'GP':e['GP'],'Tipo':'Corrida Principal'} for e in app.AGENDA_F1_2026])
        self.assertIsNone(app.proxima_corrida_agenda(app.datetime(2026,11,4),gabaritos=gabaritos))
        self.assertIn('Agenda de horários de 2026 concluída',app.html_cartao_horarios(app.datetime(2026,11,4),gabaritos=gabaritos))
        gabaritos=gabaritos.iloc[:2]
        self.assertEqual(app.proxima_corrida_agenda(app.datetime(2026,11,4),gabaritos=gabaritos)['GP'],'Catar')

    def test_reset_restaura_cartao_so_se_data_ainda_valida(self):
        vazio=pd.DataFrame()
        self.assertEqual(app.proxima_corrida_agenda(app.datetime(2026,11,4),gabaritos=vazio)['GP'],'Brasil')
        self.assertEqual(app.proxima_corrida_agenda(app.datetime(2026,11,9),gabaritos=vazio)['GP'],'Las Vegas')

    def test_nao_inventa_sprint_nas_ultimas_quatro_etapas(self):
        for e in app.AGENDA_F1_2026:
            self.assertEqual(len(e['Sessoes']),5)
            self.assertTrue(e['Fonte'].startswith('https://www.formula1.com/'))
            self.assertFalse(any('Sprint' in nome for nome,_ in e['Sessoes']))


class ApuracaoEmailTest(unittest.TestCase):
    def setUp(self):
        from threading import RLock
        self.lock=RLock();self.versao=0
        self.patch_config=patch.multiple(app,BREVO_API_KEY='chave-ficticia',BLOQUEAR_EMAILS_PALPITEIROS=False)
        self.patch_config.start()
        self.patch_emails=patch.dict(app.emails_autorizados,{'Ana':'ana@example.test','Bruno':'bruno@example.test'})
        self.patch_emails.start()
        self.real=dict.fromkeys(app.CAMPOS_PALPITE,'')
        for i in range(1,11):self.real[f'P{i}']=f'Real {i}'
        self.real.update(VoltaRapida='Hamilton',PrimeiroAbandono='Alonso',MaisUltrapassagens='Lawson')
        self.escolhas=dict(self.real)
        for i in range(1,11):self.escolhas[f'P{i}']=f'Escolha {i}'
        self.escolhas.update(P5='Real 5',PrimeiroAbandono='Bottas')
        self.palpites=pd.DataFrame([{'Usuario':'Ana','GP':'Brasil','Tipo':'Corrida Principal',**self.escolhas}])
        self.gabaritos=pd.DataFrame([{'GP':'Brasil','Tipo':'Corrida Principal',**self.real},
                                     {'GP':'Brasil','Tipo':'Classificação Principal (Pole)','Pole':'Hamilton'}])
        self.store={app.ARQUIVO_DADOS:self.palpites.copy(),app.ARQUIVO_GABARITOS:self.gabaritos.copy()}

    def tearDown(self):
        self.patch_config.stop();self.patch_emails.stop()

    def ler(self,arquivo):
        with self.lock:
            return self.store.get(arquivo,pd.DataFrame()).copy(),str(self.versao) if arquivo in self.store else None

    def escrever(self,arquivo,df,sha,mensagem):
        self.assertEqual(arquivo,app.ARQUIVO_EMAIL_APURACOES)
        with self.lock:
            self.store[arquivo]=df.copy();self.versao+=1
        return True

    def tarefas(self):return app.preparar_emails_apuracao(self.store[app.ARQUIVO_DADOS],self.store[app.ARQUIVO_GABARITOS],'Brasil')[0]

    def test_exemplo_do_anexo_220_pontos_detalhados(self):
        r=app.detalhar_apuracao_gp(self.palpites,self.gabaritos,'Ana','Brasil')
        self.assertEqual(r['total'],220);self.assertFalse(r['parcial'])
        corrida=next(s for s in r['sessoes'] if s['tipo']=='Corrida Principal')
        self.assertEqual([(l['campo'],l['pontos']) for l in corrida['linhas'] if l['pontos']],[('P5',70),('VoltaRapida',75),('MaisUltrapassagens',75)])
        self.assertEqual(corrida['bonus'],0)

    def test_pole_entra_no_total_do_gp(self):
        p=pd.concat([self.palpites,pd.DataFrame([{'Usuario':'Ana','GP':'Brasil','Tipo':'Classificação Principal (Pole)','Pole':'Hamilton'}])],ignore_index=True)
        self.assertEqual(app.detalhar_apuracao_gp(p,self.gabaritos,'Ana','Brasil')['total'],320)

    def test_gp_com_sprint_completo_2230(self):
        p=[];g=[]
        for tipo in app.sessoes_disponiveis('China'):
            campos={c:f'Valor {c}' for c in app.campos_sessao(tipo)}
            p.append({'Usuario':'Ana','GP':'China','Tipo':tipo,**campos})
            g.append({'GP':'China','Tipo':tipo,**campos})
        r=app.detalhar_apuracao_gp(pd.DataFrame(p),pd.DataFrame(g),'Ana','China')
        self.assertEqual(r['total'],2230);self.assertFalse(r['parcial']);self.assertEqual(len(r['sessoes']),4)

    def test_bonus_exclusivo_top3_top5_top10(self):
        for n,bonus in ((3,300),(5,450),(10,600)):
            with self.subTest(n=n):
                p=self.palpites.copy()
                for i in range(1,n+1):p.loc[0,f'P{i}']=self.real[f'P{i}']
                r=app.detalhar_apuracao_gp(p,self.gabaritos,'Ana','Brasil')
                corrida=next(s for s in r['sessoes'] if s['tipo']=='Corrida Principal')
                self.assertEqual(corrida['bonus'],bonus)
                self.assertEqual(r['total'],app.calcular_pontos_sessao(p.iloc[0].to_dict(),self.gabaritos.iloc[0].to_dict()))

    def test_sem_palpite_na_sessao_e_zero(self):
        r=app.detalhar_apuracao_gp(self.palpites,self.gabaritos,'Ana','Brasil')
        pole=next(s for s in r['sessoes'] if 'Pole' in s['tipo'])
        self.assertFalse(pole['enviado']);self.assertEqual(pole['subtotal'],0)
        self.assertEqual(pole['linhas'][0]['estado'],'Sem palpite')

    def test_pendencia_de_sessao_ou_especial_identifica_parcial(self):
        for g in (self.gabaritos.iloc[:1],self.gabaritos.assign(VoltaRapida='')):
            with self.subTest():
                r=app.detalhar_apuracao_gp(self.palpites,g,'Ana','Brasil');self.assertTrue(r['parcial']);self.assertTrue(r['pendentes'])
                self.assertIn('parcial',app.montar_email_apuracao(r)[0])

    def test_ultimos_palpite_e_gabarito_prevalecem(self):
        p=pd.concat([self.palpites,self.palpites.assign(P5='Errado')],ignore_index=True)
        g=pd.concat([self.gabaritos,self.gabaritos.iloc[:1].assign(VoltaRapida='Outro')],ignore_index=True)
        self.assertEqual(app.detalhar_apuracao_gp(p,g,'Ana','Brasil')['total'],75)

    def test_valores_ausentes_preservam_pontuacao_legada_e_sao_identificados(self):
        p=self.palpites.copy();g=self.gabaritos.copy()
        p.loc[0,'P1']=float('nan');g.loc[0,'P1']=float('nan')
        r=app.detalhar_apuracao_gp(p,g,'Ana','Brasil')
        self.assertEqual(r['total'],370);self.assertTrue(r['regra_legada']);self.assertTrue(r['parcial'])
        _,texto,html=app.montar_email_apuracao(r)
        self.assertIn('Regra legada de valor ausente',texto);self.assertIn('pontuação legada',html)

    def test_detalhamento_bate_com_calculo_em_500_cenarios(self):
        rng=random.Random(54)
        for _ in range(500):
            g=self.gabaritos.copy();p=self.palpites.copy()
            for c in app.campos_sessao('Corrida Principal'):
                p.loc[0,c]=rng.choice(['','X','Y',float('nan'),None])
                g.loc[0,c]=rng.choice(['','X','Y',float('nan'),None])
            r=app.detalhar_apuracao_gp(p,g,'Ana','Brasil')
            self.assertEqual(r['total'],app.calcular_pontos_sessao(p.iloc[0].to_dict(),g.iloc[0].to_dict()))

    def test_html_e_texto_tem_comparacao_pontos_e_escape(self):
        p=self.palpites.assign(Usuario='Ana <script>')
        r=app.detalhar_apuracao_gp(p,self.gabaritos,'Ana <script>','Brasil')
        with patch.object(app.urllib.request,'urlopen') as rede:
            assunto,texto,html=app.montar_email_apuracao(r,True,emitido_em='04/11/2026 14:00')
        rede.assert_not_called();self.assertIn('220 pontos',assunto)
        self.assertIn('5º colocado | Real 5 | Real 5 | 70 (Acerto)',texto)
        self.assertIn('Ana &lt;script&gt;',html);self.assertNotIn('<script>',html)
        self.assertIn('substitui',html);self.assertIn('04/11/2026 14:00',texto)

    def test_assinatura_ignora_data_de_envio_e_muda_com_resultado(self):
        t=self.tarefas()[0]
        self.store[app.ARQUIVO_DADOS]['Data_Envio']='outra data'
        self.assertEqual(self.tarefas()[0]['revisao'],t['revisao'])
        self.store[app.ARQUIVO_GABARITOS].loc[0,'P1']='Outro'
        self.assertNotEqual(self.tarefas()[0]['revisao'],t['revisao'])

    def test_cadastro_invalido_e_sem_corrida_nao_preparam_envio(self):
        with patch.dict(app.emails_autorizados,{'Ana':'invalido'}):
            tarefas,sem=app.preparar_emails_apuracao(self.palpites,self.gabaritos,'Brasil')
        self.assertEqual(tarefas,[]);self.assertEqual(sem,['Ana'])
        self.assertEqual(app.preparar_emails_apuracao(self.palpites,self.gabaritos.iloc[1:],'Brasil')[0],[])

    def test_apuracao_em_testes_entrega_e_registra_somente_admin(self):
        self.store[app.ARQUIVO_DADOS]=pd.concat([self.palpites,self.palpites.assign(Usuario='Bruno')],ignore_index=True)
        r=MagicMock();r.__enter__.return_value.status=201;r.__enter__.return_value.read.return_value=b'{"messageId":"teste"}'
        with patch.object(app,'BLOQUEAR_EMAILS_PALPITEIROS',True),patch.object(app,'_ler_dados_remotos',side_effect=self.ler),patch.object(app,'_escrever_csv',side_effect=self.escrever),patch.object(app.urllib.request,'urlopen',return_value=r) as rede:
            resultado=app.notificar_apuracao_gp('Brasil')
            self.assertEqual(resultado['aceitos'],2)
            for chamada in rede.call_args_list:
                payload=json.loads(chamada.args[0].data)
                self.assertEqual(payload['to'],[{'email':app.EMAIL_ADMIN}])
                self.assertNotIn('bcc',payload);self.assertNotIn('cc',payload)
            self.assertEqual(set(self.store[app.ARQUIVO_EMAIL_APURACOES]['Email']),{app.EMAIL_ADMIN})
            antes=rede.call_count
            self.assertEqual(app.notificar_apuracao_gp('Brasil')['ignorados'],2)
            self.assertEqual(rede.call_count,antes)

    def test_revisao_distingue_teste_admin_de_entrega_real(self):
        normal=self.tarefas()[0]['revisao']
        with patch.object(app,'BLOQUEAR_EMAILS_PALPITEIROS',True):
            self.assertNotEqual(self.tarefas()[0]['revisao'],normal)
        self.assertEqual(self.tarefas()[0]['revisao'],normal)

    def test_lote_aceito_e_mesma_revisao_nao_repete(self):
        with patch.object(app,'_ler_dados_remotos',side_effect=self.ler),patch.object(app,'_escrever_csv',side_effect=self.escrever),patch.object(app,'_enviar_email_brevo',return_value=True) as enviar:
            a=app.notificar_apuracao_gp('Brasil');b=app.notificar_apuracao_gp('Brasil')
        self.assertEqual(a['aceitos'],1);self.assertEqual(b['ignorados'],1);enviar.assert_called_once()
        self.assertEqual(enviar.call_args.args[3],'ana@example.test')
        self.assertEqual(self.store[app.ARQUIVO_EMAIL_APURACOES]['Estado'].tolist(),['Aceito'])

    def test_correcao_e_retorno_ao_resultado_antigo_enviam_atualizacao(self):
        with patch.object(app,'_ler_dados_remotos',side_effect=self.ler),patch.object(app,'_escrever_csv',side_effect=self.escrever),patch.object(app,'_enviar_email_brevo',return_value=True) as enviar:
            app.notificar_apuracao_gp('Brasil')
            self.store[app.ARQUIVO_GABARITOS].loc[0,'P1']='Novo';app.notificar_apuracao_gp('Brasil')
            self.assertIn('Apuração atualizada',enviar.call_args.args[0])
            self.store[app.ARQUIVO_GABARITOS].loc[0,'P1']='Real 1';app.notificar_apuracao_gp('Brasil')
        self.assertEqual(enviar.call_count,3)
        ids=self.store[app.ARQUIVO_EMAIL_APURACOES]['Id'];self.assertEqual(ids.nunique(),3)

    def test_falha_ou_timeout_nao_repete_sem_confirmacao_manual(self):
        with patch.object(app,'_ler_dados_remotos',side_effect=self.ler),patch.object(app,'_escrever_csv',side_effect=self.escrever),patch.object(app,'_enviar_email_brevo',side_effect=[False,True]) as enviar:
            a=app.notificar_apuracao_gp('Brasil');b=app.notificar_apuracao_gp('Brasil')
            c=app.notificar_apuracao_gp('Brasil',forcar_pendencias=True)
        self.assertEqual(a['verificar'],1);self.assertEqual(b['ignorados'],1);self.assertEqual(c['aceitos'],1);self.assertEqual(enviar.call_count,2)

    def test_reserva_ativa_bloqueia_nova_tentativa_por_dez_minutos(self):
        with patch.object(app,'_ler_dados_remotos',side_effect=self.ler),patch.object(app,'_escrever_csv',side_effect=self.escrever):
            self.assertEqual(len(app.reservar_emails_apuracao(self.tarefas())['tarefas']),1)
            self.assertEqual(app.reservar_emails_apuracao(self.tarefas(),True)['tarefas'],[])
            self.store[app.ARQUIVO_EMAIL_APURACOES]['Reservado_em']='2020-01-01T00:00:00+00:00'
            self.assertEqual(len(app.reservar_emails_apuracao(self.tarefas(),True)['tarefas']),1)

    def test_conflito_de_sha_rele_reserva_do_outro_administrador(self):
        def concorrente(arquivo,df,sha,msg):
            self.escrever(arquivo,df,sha,msg)
            raise HTTPError('https://example.test',409,'conflito',None,None)
        with patch.object(app,'_ler_dados_remotos',side_effect=self.ler),patch.object(app,'_escrever_csv',side_effect=concorrente) as escrita:
            r=app.reservar_emails_apuracao(self.tarefas())
        self.assertEqual(r['tarefas'],[]);self.assertEqual(r['ignoradas'],1);escrita.assert_called_once()

    def test_sem_reserva_persistente_nenhum_email_e_enviado(self):
        with patch.object(app,'_ler_dados_remotos',side_effect=self.ler),patch.object(app,'_escrever_csv',return_value=False),patch.object(app,'_enviar_email_brevo') as enviar:
            r=app.notificar_apuracao_gp('Brasil')
        self.assertTrue(r['erro']);enviar.assert_not_called()

    def test_falha_no_registro_final_preserva_reserva_e_nao_duplica(self):
        def escrita(arquivo,df,sha,msg):
            if 'Aceito' in df['Estado'].values:raise OSError('indisponível')
            return self.escrever(arquivo,df,sha,msg)
        with patch.object(app,'_ler_dados_remotos',side_effect=self.ler),patch.object(app,'_escrever_csv',side_effect=escrita),patch.object(app,'_enviar_email_brevo',return_value=True) as enviar:
            a=app.notificar_apuracao_gp('Brasil');b=app.notificar_apuracao_gp('Brasil')
        self.assertEqual(a['aceitos'],1);self.assertTrue(a['erro']);self.assertEqual(b['ignorados'],1);enviar.assert_called_once()
        self.assertEqual(self.store[app.ARQUIVO_EMAIL_APURACOES].iloc[-1]['Estado'],'Em envio')

    def test_sem_chave_ou_corrida_sem_homologar_nao_dispara(self):
        with patch.object(app,'BREVO_API_KEY',None),patch.object(app,'_ler_dados_remotos') as ler,patch.object(app,'_enviar_email_brevo') as enviar:
            self.assertTrue(app.notificar_apuracao_gp('Brasil')['erro']);ler.assert_not_called();enviar.assert_not_called()
        self.store[app.ARQUIVO_GABARITOS]=self.gabaritos.iloc[1:]
        with patch.object(app,'_ler_dados_remotos',side_effect=self.ler),patch.object(app,'_enviar_email_brevo') as enviar:
            self.assertTrue(app.notificar_apuracao_gp('Brasil')['erro']);enviar.assert_not_called()

    def test_lote_multiplo_preserva_resultados_e_progresso(self):
        self.store[app.ARQUIVO_DADOS]=pd.concat([self.palpites,self.palpites.assign(Usuario='Bruno')],ignore_index=True)
        progresso=MagicMock()
        with patch.object(app,'_ler_dados_remotos',side_effect=self.ler),patch.object(app,'_escrever_csv',side_effect=self.escrever),patch.object(app,'_enviar_email_brevo',return_value=True) as enviar:
            r=app.notificar_apuracao_gp('Brasil',progresso)
        self.assertEqual(r['aceitos'],2);self.assertEqual(enviar.call_count,2)
        self.assertEqual(progresso.call_args.args,(2,2))
        pd.testing.assert_frame_equal(self.store[app.ARQUIVO_DADOS],pd.concat([self.palpites,self.palpites.assign(Usuario='Bruno')],ignore_index=True))
        pd.testing.assert_frame_equal(self.store[app.ARQUIVO_GABARITOS],self.gabaritos)


class ResetGabaritoTest(unittest.TestCase):
    ler=ApuracaoEmailTest.ler
    tarefas=ApuracaoEmailTest.tarefas
    tearDown=ApuracaoEmailTest.tearDown

    def setUp(self):
        ApuracaoEmailTest.setUp(self)
        self.store[app.ARQUIVO_GABARITOS]=pd.concat([self.gabaritos,self.gabaritos.assign(GP='México')],ignore_index=True)
        agora=app.datetime.now(app.pytz.UTC).isoformat()
        registros=[]
        for usuario,gp in [('Ana','Brasil'),('Bruno','México')]:
            registro=dict.fromkeys(app.COLUNAS_EMAIL_APURACOES,'')
            registro.update(Id=f'teste_{usuario}',Usuario=usuario,GP=gp,Email='teste@example.test',Revisao='anterior',Estado='Aceito',Reservado_em=agora,Atualizado_em=agora)
            registros.append(registro)
        self.store[app.ARQUIVO_EMAIL_APURACOES]=pd.DataFrame(registros)

    def escrever(self,arquivo,df,sha,mensagem):
        self.assertIn(arquivo,(app.ARQUIVO_EMAIL_APURACOES,app.ARQUIVO_GABARITOS))
        with self.lock:self.store[arquivo]=df.copy();self.versao+=1
        return True

    def assinatura(self):return app.assinatura_gabarito_gp(self.store[app.ARQUIVO_GABARITOS],'Brasil')

    def test_reset_remove_so_gabaritos_do_gp_preservando_palpites_e_outros_gps(self):
        palpites=self.store[app.ARQUIVO_DADOS].copy()
        outros=self.store[app.ARQUIVO_GABARITOS].query("GP == 'México'").copy()
        with patch.object(app,'_ler_dados_remotos',side_effect=self.ler),patch.object(app,'_escrever_csv',side_effect=self.escrever),patch.object(app,'_enviar_email_brevo') as enviar:
            r=app.resetar_gabarito_gp('Brasil',self.assinatura())
        self.assertTrue(r['ok']);self.assertEqual(r['removidos'],2);enviar.assert_not_called()
        pd.testing.assert_frame_equal(self.store[app.ARQUIVO_DADOS],palpites)
        pd.testing.assert_frame_equal(self.store[app.ARQUIVO_GABARITOS],outros)
        controle=self.store[app.ARQUIVO_EMAIL_APURACOES]
        self.assertTrue((controle.loc[controle['GP']=='Brasil','Estado']=='Resetado').all())
        self.assertEqual(controle.loc[controle['GP']=='México','Estado'].tolist(),['Aceito'])

    def test_reset_libera_apuracao_identica_a_anterior(self):
        with patch.object(app,'_ler_dados_remotos',side_effect=self.ler),patch.object(app,'_escrever_csv',side_effect=self.escrever):
            self.store[app.ARQUIVO_EMAIL_APURACOES]=pd.DataFrame()
            reserva=app.reservar_emails_apuracao(self.tarefas())
            app.concluir_emails_apuracao({reserva['tarefas'][0]['id']:True})
            g=self.store[app.ARQUIVO_GABARITOS].copy()
            self.assertTrue(app.resetar_gabarito_gp('Brasil',self.assinatura())['ok'])
            self.store[app.ARQUIVO_GABARITOS]=g
            nova=app.reservar_emails_apuracao(self.tarefas())
        self.assertEqual(len(nova['tarefas']),1);self.assertFalse(nova['tarefas'][0]['atualizacao'])

    def test_envio_ativo_bloqueia_reset_antes_de_remover_dados(self):
        self.store[app.ARQUIVO_EMAIL_APURACOES].loc[0,'Estado']='Em envio'
        g=self.store[app.ARQUIVO_GABARITOS].copy()
        with patch.object(app,'_ler_dados_remotos',side_effect=self.ler),patch.object(app,'_escrever_csv',side_effect=self.escrever) as escrita:
            r=app.resetar_gabarito_gp('Brasil',self.assinatura())
        self.assertFalse(r['ok']);self.assertIn('andamento',r['erro']);escrita.assert_not_called()
        pd.testing.assert_frame_equal(self.store[app.ARQUIVO_GABARITOS],g)

    def test_gabarito_alterado_desde_previa_nao_e_removido(self):
        assinatura=self.assinatura();self.store[app.ARQUIVO_GABARITOS].loc[0,'P1']='Mudou'
        with patch.object(app,'_ler_dados_remotos',side_effect=self.ler),patch.object(app,'_escrever_csv') as escrita:
            r=app.resetar_gabarito_gp('Brasil',assinatura)
        self.assertFalse(r['ok']);self.assertIn('mudou',r['erro']);escrita.assert_not_called()

    def test_conflito_de_sha_preserva_alteracao_em_outro_gp(self):
        conflito=[False]
        def escrever(arquivo,df,sha,msg):
            if arquivo==app.ARQUIVO_GABARITOS and not conflito[0]:
                conflito[0]=True
                self.store[arquivo].loc[self.store[arquivo]['GP']=='México','P1']='Resultado novo'
                raise HTTPError('https://example.test',409,'conflito',None,None)
            return self.escrever(arquivo,df,sha,msg)
        with patch.object(app,'_ler_dados_remotos',side_effect=self.ler),patch.object(app,'_escrever_csv',side_effect=escrever):
            r=app.resetar_gabarito_gp('Brasil',self.assinatura())
        self.assertTrue(r['ok']);self.assertTrue((self.store[app.ARQUIVO_GABARITOS]['P1']=='Resultado novo').all())

    def test_falha_ao_remover_gabarito_nao_libera_emails_antigos(self):
        g=self.store[app.ARQUIVO_GABARITOS].copy()
        def escrever(arquivo,df,sha,msg):
            return False if arquivo==app.ARQUIVO_GABARITOS else self.escrever(arquivo,df,sha,msg)
        with patch.object(app,'_ler_dados_remotos',side_effect=self.ler),patch.object(app,'_escrever_csv',side_effect=escrever):
            r=app.resetar_gabarito_gp('Brasil',self.assinatura())
        self.assertFalse(r['ok']);pd.testing.assert_frame_equal(self.store[app.ARQUIVO_GABARITOS],g)
        self.assertEqual(self.store[app.ARQUIVO_EMAIL_APURACOES].iloc[0]['Estado'],'Aceito')
        self.assertEqual(self.store[app.ARQUIVO_EMAIL_APURACOES].iloc[-1]['Estado'],'Reset cancelado')

    def test_falha_no_controle_final_pode_ser_concluida_apos_dez_minutos(self):
        def escrever(arquivo,df,sha,msg):
            if arquivo==app.ARQUIVO_EMAIL_APURACOES and 'Resetado' in df['Estado'].values:raise OSError('indisponível')
            return self.escrever(arquivo,df,sha,msg)
        with patch.object(app,'_ler_dados_remotos',side_effect=self.ler),patch.object(app,'_escrever_csv',side_effect=escrever):
            r=app.resetar_gabarito_gp('Brasil',self.assinatura())
        self.assertFalse(r['ok']);self.assertEqual(r['removidos'],2);self.assertIn('pendente',r['erro'])
        self.store[app.ARQUIVO_EMAIL_APURACOES]['Reservado_em']='2020-01-01T00:00:00+00:00'
        with patch.object(app,'_ler_dados_remotos',side_effect=self.ler),patch.object(app,'_escrever_csv',side_effect=self.escrever):
            r=app.resetar_gabarito_gp('Brasil',self.assinatura())
        self.assertTrue(r['ok']);self.assertEqual(r['removidos'],0)

    def test_sem_controle_persistente_nao_remove_gabarito(self):
        g=self.store[app.ARQUIVO_GABARITOS].copy()
        with patch.object(app,'_ler_dados_remotos',side_effect=self.ler),patch.object(app,'_escrever_csv',return_value=False):
            self.assertFalse(app.resetar_gabarito_gp('Brasil',self.assinatura())['ok'])
        pd.testing.assert_frame_equal(self.store[app.ARQUIVO_GABARITOS],g)

    def test_reset_em_andamento_bloqueia_reserva_de_novos_emails(self):
        with patch.object(app,'_ler_dados_remotos',side_effect=self.ler),patch.object(app,'_escrever_csv',side_effect=self.escrever):
            app._reservar_reset_gp('Brasil')
            self.assertEqual(app.reservar_emails_apuracao(self.tarefas())['tarefas'],[])

    def test_gabarito_que_muda_antes_do_envio_cancela_lote_sem_disparar(self):
        original=app.reservar_emails_apuracao
        def reservar(*args,**kwargs):
            reserva=original(*args,**kwargs)
            self.store[app.ARQUIVO_GABARITOS]=self.store[app.ARQUIVO_GABARITOS].query("GP != 'Brasil'")
            return reserva
        with patch.object(app,'_ler_dados_remotos',side_effect=self.ler),patch.object(app,'_escrever_csv',side_effect=self.escrever),patch.object(app,'reservar_emails_apuracao',side_effect=reservar),patch.object(app,'_enviar_email_brevo') as enviar:
            r=app.notificar_apuracao_gp('Brasil')
        self.assertIn('mudou',r['erro']);enviar.assert_not_called()
        self.assertEqual(self.store[app.ARQUIVO_EMAIL_APURACOES].iloc[-1]['Estado'],'Cancelado')

    def test_conclusao_tardia_nao_sobrescreve_estado_resetado(self):
        self.store[app.ARQUIVO_EMAIL_APURACOES].loc[0,'Estado']='Resetado'
        with patch.object(app,'_ler_dados_remotos',side_effect=self.ler),patch.object(app,'_escrever_csv',side_effect=self.escrever):
            app.concluir_emails_apuracao({'teste_Ana':True})
        self.assertEqual(self.store[app.ARQUIVO_EMAIL_APURACOES].iloc[0]['Estado'],'Resetado')


class PrazoPalpiteTest(unittest.TestCase):
    def setUp(self):
        self.vazio=pd.DataFrame()
        self.inicio=app.fuso_br.localize(app.datetime(2026,11,8,14,0,0))
        self.limite=self.inicio-app.timedelta(minutes=1)
        self.dados={'Usuario':'Participante teste','GP':'Brasil','Tipo':'Corrida Principal','Data_Envio':'01/01/2026 00:00:00','P1':'Max Verstappen'}

    def test_abre_antes_do_limite_e_fecha_exatamente_um_minuto_antes(self):
        antes=self.limite-app.timedelta(microseconds=1)
        self.assertTrue(app.estado_prazo_palpite('Brasil','Corrida Principal',self.vazio,antes)['aberto'])
        for agora in (self.limite,self.limite+app.timedelta(seconds=1),self.inicio):
            with self.subTest(agora=agora):
                estado=app.estado_prazo_palpite('Brasil','Corrida Principal',self.vazio,agora)
                self.assertFalse(estado['aberto']);self.assertEqual(estado['limite'],self.limite)

    def test_pole_fecha_sabado_sem_fechar_corrida_de_domingo(self):
        agora=app.fuso_br.localize(app.datetime(2026,11,7,14,59))
        self.assertFalse(app.estado_prazo_palpite('Brasil','Classificação Principal (Pole)',self.vazio,agora)['aberto'])
        self.assertTrue(app.estado_prazo_palpite('Brasil','Corrida Principal',self.vazio,agora)['aberto'])

    def test_pole_homologada_nao_retira_gp_nem_fecha_corrida(self):
        g=pd.DataFrame([{'GP':'Brasil','Tipo':'Classificação Principal (Pole)'}])
        agora=app.fuso_br.localize(app.datetime(2026,11,4,12))
        self.assertIn('Brasil',app.gps_disponiveis_palpite(g,agora))
        self.assertFalse(app.estado_prazo_palpite('Brasil','Classificação Principal (Pole)',g,agora)['aberto'])
        self.assertTrue(app.estado_prazo_palpite('Brasil','Corrida Principal',g,agora)['aberto'])

    def test_corrida_homologada_retira_gp_e_proximo_e_las_vegas(self):
        g=pd.DataFrame([{'GP':'Brasil','Tipo':'Corrida Principal'}])
        agora=app.fuso_br.localize(app.datetime(2026,11,4,12))
        gps=app.gps_disponiveis_palpite(g,agora)
        self.assertNotIn('Brasil',gps);self.assertEqual(gps[0],'Las Vegas')

    def test_prazos_encerrados_avancam_mesmo_sem_gabarito(self):
        gps=app.gps_disponiveis_palpite(self.vazio,self.limite)
        self.assertNotIn('Brasil',gps);self.assertEqual(gps[0],'Las Vegas')

    def test_reset_nao_reabre_horario_encerrado(self):
        self.assertFalse(app.estado_prazo_palpite('Brasil','Corrida Principal',self.vazio,self.inicio)['aberto'])
        antes=self.limite-app.timedelta(days=2)
        self.assertTrue(app.estado_prazo_palpite('Brasil','Corrida Principal',self.vazio,antes)['aberto'])

    def test_horario_utc_ou_brasilia_produz_mesma_tranca(self):
        utc=self.limite.astimezone(app.pytz.UTC)
        a=app.estado_prazo_palpite('Brasil','Corrida Principal',self.vazio,utc)
        b=app.estado_prazo_palpite('Brasil','Corrida Principal',self.vazio,self.limite)
        self.assertEqual(a,b)

    def test_virada_de_data_de_las_vegas(self):
        agora=app.fuso_br.localize(app.datetime(2026,11,4,12))
        corrida=app.estado_prazo_palpite('Las Vegas','Corrida Principal',self.vazio,agora)
        pole=app.estado_prazo_palpite('Las Vegas','Classificação Principal (Pole)',self.vazio,agora)
        self.assertEqual(corrida['limite'].strftime('%d/%m %H:%M:%S'),'22/11 00:59:00')
        self.assertEqual(pole['limite'].strftime('%d/%m %H:%M:%S'),'21/11 00:59:00')

    def test_sprint_e_pole_sprint_tem_prazos_independentes(self):
        sessoes=[('Classificação Sprint','2026-03-13T11:00:00+00:00'),('Sprint','2026-03-14T15:00:00+00:00'),('Classificação','2026-03-14T18:00:00+00:00'),('Corrida','2026-03-15T17:00:00+00:00')]
        agenda=[{'GP':'China','Sessoes':sessoes}]
        for tipo in app.SESSOES:
            with self.subTest(tipo=tipo):
                inicio=next(app.datetime.fromisoformat(i) for n,i in sessoes if n in app.NOMES_HORARIO_PALPITE[tipo])
                self.assertTrue(app.estado_prazo_palpite('China',tipo,self.vazio,inicio-app.timedelta(seconds=61),agenda)['aberto'])
                self.assertFalse(app.estado_prazo_palpite('China',tipo,self.vazio,inicio-app.timedelta(seconds=60),agenda)['aberto'])

    def test_sem_horario_duplicado_ou_sem_fuso_bloqueia(self):
        base={'GP':'Brasil','Sessoes':[('Corrida','2026-11-08T14:00:00')]}
        for agenda in ([],[base],[base,base]):
            with self.subTest(agenda=agenda):
                estado=app.estado_prazo_palpite('Brasil','Corrida Principal',self.vazio,self.limite-app.timedelta(days=1),agenda)
                self.assertFalse(estado['aberto']);self.assertIn('Horário',estado['motivo'])

    def test_ano_futuro_e_gp_passado_sem_agenda_nao_abrem(self):
        agora=app.fuso_br.localize(app.datetime(2027,1,1,12))
        self.assertEqual(app.gps_disponiveis_palpite(self.vazio,agora),[])
        self.assertFalse(app.estado_prazo_palpite('Austrália','Corrida Principal',self.vazio,agora)['aberto'])

    def test_brasil_nao_tem_sprint_cadastrada(self):
        e=app.estado_prazo_palpite('Brasil','Corrida Sprint',self.vazio,self.limite-app.timedelta(days=1))
        self.assertFalse(e['aberto']);self.assertIn('não está cadastrada',e['motivo'])

    def ler(self,arquivo):return self.vazio.copy(),None

    def test_gravacao_antes_do_limite_permitida(self):
        with patch.object(app,'agora_brasilia',return_value=self.limite-app.timedelta(microseconds=1)),patch.object(app,'_ler_dados_remotos',side_effect=self.ler),patch.object(app,'_escrever_csv',return_value=True) as escrever,patch.object(app,'registrar_historico') as historico:
            self.assertTrue(app.guardar_dados(self.dados,app.ARQUIVO_DADOS))
        escrever.assert_called_once();historico.assert_called_once()

    def test_gravacao_fora_do_prazo_nao_salva_nem_registra_historico(self):
        with patch.object(app,'agora_brasilia',return_value=self.limite),patch.object(app,'_ler_dados_remotos',side_effect=self.ler),patch.object(app,'_escrever_csv') as escrever,patch.object(app,'registrar_historico') as historico:
            self.assertFalse(app.guardar_dados(self.dados,app.ARQUIVO_DADOS))
        escrever.assert_not_called();historico.assert_not_called()

    def test_alteracao_de_palpite_tambem_e_bloqueada(self):
        def ler(arquivo):return (pd.DataFrame([self.dados]),'sha') if arquivo==app.ARQUIVO_DADOS else (self.vazio,None)
        with patch.object(app,'agora_brasilia',return_value=self.limite),patch.object(app,'_ler_dados_remotos',side_effect=ler),patch.object(app,'_escrever_csv') as escrever:
            self.assertFalse(app.guardar_dados(dict(self.dados,P1='Lewis Hamilton'),app.ARQUIVO_DADOS))
        escrever.assert_not_called()

    def test_data_envio_forjada_e_cache_antigo_nao_burlam_homologacao(self):
        g=pd.DataFrame([{'GP':'Brasil','Tipo':'Corrida Principal'}])
        def ler(arquivo):return (g,None) if arquivo==app.ARQUIVO_GABARITOS else (self.vazio,None)
        with patch.object(app,'agora_brasilia',return_value=self.limite-app.timedelta(days=1)),patch.object(app,'ler_dados',return_value=(self.vazio,None)),patch.object(app,'_ler_dados_remotos',side_effect=ler),patch.object(app,'_escrever_csv') as escrever:
            self.assertFalse(app.guardar_dados(self.dados,app.ARQUIVO_DADOS))
        escrever.assert_not_called()

    def test_prazo_e_reavaliado_depois_de_conflito_sha(self):
        relogio=[self.limite-app.timedelta(seconds=1)]
        def agora(valor=None):return valor if valor is not None else relogio[0]
        def escrever(*args):
            relogio[0]=self.limite
            raise HTTPError('https://example.test',409,'conflito',None,None)
        with patch.object(app,'agora_brasilia',side_effect=agora),patch.object(app,'_ler_dados_remotos',side_effect=self.ler),patch.object(app,'_escrever_csv',side_effect=escrever) as escrita,patch.object(app,'registrar_historico') as historico:
            self.assertFalse(app.guardar_dados(self.dados,app.ARQUIVO_DADOS))
        escrita.assert_called_once();historico.assert_not_called()

    def test_falha_ao_confirmar_gabaritos_nao_permite_gravar(self):
        def ler(arquivo):
            if arquivo==app.ARQUIVO_GABARITOS:raise OSError('sem conexão')
            return self.vazio,None
        with patch.object(app,'_ler_dados_remotos',side_effect=ler),patch.object(app,'_escrever_csv') as escrever:
            self.assertFalse(app.guardar_dados(self.dados,app.ARQUIVO_DADOS))
        escrever.assert_not_called()

    def test_edicao_admin_continua_possivel_com_historico(self):
        with patch.object(app,'agora_brasilia',return_value=self.inicio),patch.object(app,'_ler_dados_remotos',side_effect=self.ler),patch.object(app,'_escrever_csv',return_value=True) as escrever,patch.object(app,'registrar_historico') as historico,patch.object(app,'_validar_gravacao_palpite') as validar:
            self.assertTrue(app.guardar_dados(self.dados,app.ARQUIVO_DADOS,eh_edicao_admin=True))
        validar.assert_not_called();escrever.assert_called_once();self.assertIn('Admin',historico.call_args.args[-1])


class CentralF1PublicaTest(unittest.TestCase):
    def setUp(self):
        from threading import RLock
        self.memoria={'lock':RLock(),'dados':{},'tentativas':{}}
        self.patch_memoria=patch.object(app,'_memoria_f1_publica',return_value=self.memoria)
        self.patch_memoria.start()
        app.consultar_f1_publica.clear();app.carregar_central_f1.clear();app.consultar_fotos_f1.clear()

    def tearDown(self):
        self.patch_memoria.stop()
        app.consultar_f1_publica.clear();app.carregar_central_f1.clear();app.consultar_fotos_f1.clear()

    def piloto(self,ano=2026,rodada=19,pontos='380'):
        return {'MRData':{'StandingsTable':{'season':str(ano),'StandingsLists':[{'season':str(ano),'round':str(rodada),'DriverStandings':[
            {'position':'1','points':pontos,'wins':'9','Driver':{'driverId':'antonelli','code':'ANT','givenName':'Andrea Kimi','familyName':'Antonelli','permanentNumber':'12','nationality':'Italian'},'Constructors':[{'constructorId':'mercedes','name':'Mercedes'}]},
            {'position':'2','points':'261','wins':'3','Driver':{'driverId':'max_verstappen','code':'VER','givenName':'Max','familyName':'Verstappen','permanentNumber':'3','nationality':'Dutch'},'Constructors':[{'constructorId':'red_bull','name':'Red Bull'}]}]}]}}}

    def equipe(self,ano=2026):
        return {'MRData':{'StandingsTable':{'season':str(ano),'StandingsLists':[{'season':str(ano),'round':'19','ConstructorStandings':[
            {'position':'1','points':'630','wins':'12','Constructor':{'constructorId':'mercedes','name':'Mercedes','nationality':'German'}}]}]}}}

    def resultado(self,ano=2026):
        piloto=self.piloto()['MRData']['StandingsTable']['StandingsLists'][0]['DriverStandings'][0]['Driver']
        return {'MRData':{'RaceTable':{'season':str(ano),'Races':[{'season':str(ano),'round':'19','raceName':'GP de teste','date':'2026-11-01','time':'20:00:00Z','Circuit':{'circuitId':'rodriguez','circuitName':'Circuito de teste'},'Results':[
            {'position':'1','points':'25','grid':'3','laps':'71','status':'Finished','Driver':piloto,'Constructor':{'name':'Mercedes','constructorId':'mercedes'},'Time':{'time':'1:30:00.000'},'FastestLap':{'rank':'1','Time':{'time':'1:19.000'}}}]}]}}}

    def passar_intervalo(self,tipo,ano=2026):
        self.memoria['tentativas'][(tipo,ano)]-=61
        app.consultar_f1_publica.clear()

    def test_relogio_invalida_cache_uma_vez_por_sinal(self):
        componente=MagicMock(side_effect=[0,1,1,2])
        with patch('streamlit.components.v1.declare_component',return_value=componente), patch.object(app,'_pasta_relogio_f1',return_value='/tmp/f1-relogio-teste'), patch.object(app.st,'session_state',{}), patch.object(app,'carregar_central_f1') as carregar:
            app.ativar_relogio_f1(2026)
            carregar.clear.assert_not_called()
            app.ativar_relogio_f1(2026)
            self.assertEqual(carregar.clear.call_count,1)
            app.ativar_relogio_f1(2026)
            self.assertEqual(carregar.clear.call_count,1)
            app.ativar_relogio_f1(2026)
            self.assertEqual(carregar.clear.call_count,2)

    def test_normaliza_classificacao_preservando_posicoes_e_vitorias(self):
        dados=app.normalizar_fonte_f1('pilotos',self.piloto(),2026)
        self.assertEqual(dados['rodada'],19)
        self.assertEqual(dados['registros'][0]['Piloto'],'Kimi Antonelli')
        self.assertEqual(dados['registros'][0]['Pontos'],380)
        self.assertEqual(dados['registros'][0]['Vitórias'],9)
        self.assertEqual([r['Posição'] for r in dados['registros']],[1,2])

    def test_pontos_fracionarios_nao_sao_arredondados_para_inteiro(self):
        dados=app.normalizar_fonte_f1('pilotos',self.piloto(pontos='380.5'),2026)
        self.assertEqual(dados['registros'][0]['Pontos'],380.5)
        self.assertEqual(app.pontos_publicos_f1(380.5),'380,5')
        self.assertEqual(app.pontos_publicos_f1(0.25),'0,25')
        self.assertEqual(app.pontos_publicos_f1(1000),'1.000')

    def test_equipe_e_resultado_com_grid_e_volta_rapida(self):
        equipe=app.normalizar_fonte_f1('equipes',self.equipe(),2026)
        resultado=app.normalizar_fonte_f1('resultado',self.resultado(),2026)
        self.assertEqual(equipe['registros'][0]['Pontos'],630)
        r=resultado['registros'][0]
        self.assertEqual(r['Ganho de posições'],2)
        self.assertTrue(r['Volta mais rápida'])
        self.assertEqual(r['Pontos'],25)
        self.assertEqual(r['Melhor volta'],'1:19.000')

    def test_grid_zero_nao_vira_falsa_contagem_de_ultrapassagens(self):
        dados=self.resultado();dados['MRData']['RaceTable']['Races'][0]['Results'][0]['grid']='0'
        r=app.normalizar_fonte_f1('resultado',dados,2026)['registros'][0]
        self.assertIsNone(r['Grid']);self.assertIsNone(r['Ganho de posições'])

    def test_resposta_de_outra_temporada_e_recusada(self):
        with self.assertRaises(ValueError):app.normalizar_fonte_f1('pilotos',self.piloto(ano=2025),2026)
        with self.assertRaises(ValueError):app.normalizar_fonte_f1('resultado',self.resultado(ano=2025),2026)

    def test_proxima_corrida_atualiza_rodada_e_pontos_sem_mudar_codigo(self):
        with patch.object(app,'_http_json_f1',side_effect=[self.piloto(),self.piloto(rodada=20,pontos='405')]) as http:
            a=app.consultar_f1_publica('pilotos',2026)
            self.passar_intervalo('pilotos')
            b=app.consultar_f1_publica('pilotos',2026)
            self.assertEqual(a['dados']['rodada'],19)
            self.assertEqual(b['dados']['rodada'],20)
            self.assertEqual(b['dados']['registros'][0]['Pontos'],405)
            self.assertEqual(http.call_count,2)

    def test_revisao_de_pontos_na_mesma_rodada_e_aceita(self):
        with patch.object(app,'_http_json_f1',side_effect=[self.piloto(),self.piloto(pontos='375')]):
            app.consultar_f1_publica('pilotos',2026)
            self.passar_intervalo('pilotos')
            b=app.consultar_f1_publica('pilotos',2026)
            self.assertEqual(b['dados']['registros'][0]['Pontos'],375)

    def test_cliques_repetidos_nao_disparam_novas_consultas(self):
        with patch.object(app,'_http_json_f1',return_value=self.piloto()) as http:
            app.consultar_f1_publica('pilotos',2026)
            app.consultar_f1_publica.clear()
            app.consultar_f1_publica('pilotos',2026)
            self.assertEqual(http.call_count,1)

    def test_falha_preserva_ultima_consulta_e_seu_horario(self):
        from urllib.error import URLError
        with patch.object(app,'_http_json_f1',side_effect=[self.piloto(pontos='390'),URLError('offline')]):
            a=app.consultar_f1_publica('pilotos',2026)
            self.passar_intervalo('pilotos')
            b=app.consultar_f1_publica('pilotos',2026)
            self.assertEqual(b['dados'],a['dados'])
            self.assertEqual(b['consultado_em'],a['consultado_em'])
            self.assertIsNotNone(b['erro'])
            self.assertFalse(b['backup'])

    def test_indisponibilidade_inicial_mostra_copia_identificada(self):
        from urllib.error import URLError
        with patch.object(app,'_http_json_f1',side_effect=URLError('offline')):
            r=app.consultar_f1_publica('pilotos',2026)
            self.assertTrue(r['backup'])
            self.assertEqual(r['dados']['temporada'],2026)
            self.assertGreater(len(r['dados']['registros']),0)
            self.assertIsNotNone(r['erro'])
            outro=app.consultar_f1_publica('pilotos',2027)
            self.assertIsNone(outro['dados'])

    def test_resposta_antiga_nao_substitui_rodada_mais_nova(self):
        with patch.object(app,'_http_json_f1',side_effect=[self.piloto(rodada=20,pontos='405'),self.piloto(rodada=19)]):
            a=app.consultar_f1_publica('pilotos',2026)
            self.passar_intervalo('pilotos')
            b=app.consultar_f1_publica('pilotos',2026)
            self.assertEqual(b['dados'],a['dados'])
            self.assertIsNotNone(b['erro'])

    def test_temporada_nova_vazia_nao_reutiliza_pontos_de_2026(self):
        payload={'MRData':{'StandingsTable':{'season':'2027','StandingsLists':[]}}}
        with patch.object(app,'_http_json_f1',return_value=payload):
            r=app.consultar_f1_publica('pilotos',2027)
            self.assertEqual(r['dados']['registros'],[])
            self.assertEqual(r['dados']['rodada'],0)
            self.assertFalse(r['backup'])

    def test_fotos_aceitam_so_url_de_imagem_do_dominio_esperado(self):
        fotos=app.normalizar_fotos_f1([{'name_acronym':'ANT','headshot_url':'https://media.formula1.com/piloto.png','team_colour':'00ff99'},
                                      {'name_acronym':'VER','headshot_url':'javascript:alert(1)','team_colour':'x;bad'},
                                      {'name_acronym':'HIR','headshot_url':None}])
        self.assertTrue(fotos['ANT']['foto'].startswith('https://media.formula1.com/'))
        self.assertEqual(fotos['VER']['foto'],'')
        self.assertEqual(fotos['VER']['cor'],'627693')
        self.assertEqual(fotos['HIR']['foto'],'')

    def test_http_publico_nao_envia_token_do_github(self):
        import json
        resposta=MagicMock();resposta.__enter__.return_value.read.return_value=json.dumps({'ok':True}).encode()
        with patch.object(app.urllib.request,'urlopen',return_value=resposta) as http:
            self.assertEqual(app._http_json_f1('https://api.jolpi.ca/ergast/f1/2026/driverstandings/'),{'ok':True})
            pedido=http.call_args.args[0]
            self.assertIsNone(pedido.get_header('Authorization'))
            self.assertNotIn(str(app.GITHUB_TOKEN),str(pedido.header_items()))

    def test_resultado_malformado_nao_apaga_classificacao(self):
        with patch.object(app,'_http_json_f1',return_value={'MRData':{'StandingsTable':None}}):
            r=app.consultar_f1_publica('pilotos',2026)
            self.assertTrue(r['backup']);self.assertIsNotNone(r['erro'])


if __name__=='__main__':
    unittest.main()
