from django.test import TestCase
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.urls import reverse
from .models import Formulario, VersaoFormulario
from .forms import FormularioDinamico

class FormularioTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser(username="gestor", password="teste", email="a@example.org")
        self.formulario = Formulario.objects.create(titulo="Inscrição", tipo="inscricao", criado_por=self.user)
        self.versao = VersaoFormulario.objects.create(formulario=self.formulario, publicada=True, estrutura=[
            {"chave":"nome", "tipo":"texto_curto", "titulo":"Nome", "obrigatoria":True},
            {"chave":"escolha", "tipo":"multipla_escolha", "titulo":"Escolha", "opcoes":["Sim","Não"], "destinos":{"Não":"fim"}},
            {"chave":"detalhe", "tipo":"texto_curto", "titulo":"Detalhe", "obrigatoria":True},
            {"chave":"fim", "tipo":"secao", "titulo":"Fim"},
        ])
    def test_publicada_imutavel(self):
        self.versao.estrutura[0]["titulo"]="Outro"
        with self.assertRaises(ValidationError): self.versao.save()
    def test_validacao_e_desvio(self):
        f=FormularioDinamico({"nome":"Maria", "escolha":"Não", "detalhe":"forjado"}, versao=self.versao)
        self.assertTrue(f.is_valid(), f.errors)
        r=f.salvar(self.user)
        self.assertFalse(r.itens.filter(chave="detalhe").exists())
        self.assertEqual(r.itens.get(chave="nome").valor,"Maria")
        self.assertFalse(FormularioDinamico({"nome":"", "escolha":"Sim"},versao=self.versao).is_valid())
    def test_rascunho(self):
        f=FormularioDinamico({},versao=self.versao,finalizar=False)
        self.assertTrue(f.is_valid(),f.errors)
        self.assertFalse(f.salvar(self.user).enviada)
    def test_editor_permissao_e_renderizacao(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse("formularios_lista")).status_code,200)
        self.assertEqual(self.client.get(reverse("formularios_editar",args=[self.formulario.pk])).status_code,200)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("formularios_lista")).status_code,302)

    def test_tipos_e_persistencia(self):
        estrutura = [
            {"chave":"texto", "tipo":"paragrafo", "titulo":"Texto"},
            {"chave":"multi", "tipo":"caixas_selecao", "titulo":"Múltiplas", "opcoes":["A","B"]},
            {"chave":"grade", "tipo":"grade_multipla_escolha", "titulo":"Grade", "linhas":["Linha 1"], "opcoes":["A","B"]},
            {"chave":"escala", "tipo":"escala_linear", "titulo":"Nota", "minimo":1,"maximo":5},
            {"chave":"data", "tipo":"data", "titulo":"Dia"},
            {"chave":"hora", "tipo":"horario", "titulo":"Hora"},
        ]
        v=VersaoFormulario.objects.create(formulario=self.formulario,numero=2,publicada=True,estrutura=estrutura)
        f=FormularioDinamico({"texto":"Teste", "multi":["A","B"],"grade__0":"A","escala":"4","data":"2027-01-01","hora":"14:30"},versao=v)
        self.assertTrue(f.is_valid(),f.errors)
        resposta=f.salvar(self.user)
        self.assertEqual(resposta.itens.get(chave="multi").valor,["A","B"])
        self.assertEqual(resposta.itens.get(chave="escala").valor,4)
    def test_tipo_incompativel_na_atividade(self):
        from core.models import Atividade
        atividade=Atividade(formulario_avaliacao=self.versao)
        with self.assertRaises(ValidationError): atividade.clean()
    def test_editor_publica_nova_versao(self):
        import json
        self.client.force_login(self.user)
        self.client.post(reverse("formularios_editar",args=[self.formulario.pk]),{"titulo":"Inscrição", "tipo":"inscricao", "descricao":"", "estrutura":json.dumps(self.versao.estrutura), "acao":"publicar"})
        self.assertEqual(self.formulario.versoes.count(),2)
        self.assertTrue(self.formulario.versoes.get(numero=2).publicada)

    def test_avaliacao_dinamica_no_fluxo_real(self):
        from datetime import timedelta
        from django.utils import timezone
        from core.models import Atividade, Inscricao, Trabalho, DesignacaoAvaliacao, Avaliacao
        f=Formulario.objects.create(titulo="Parecer",tipo="avaliacao",criado_por=self.user)
        v=VersaoFormulario.objects.create(formulario=f,publicada=True,estrutura=[{"chave":"parecer","tipo":"paragrafo","titulo":"Parecer","obrigatoria":True}])
        agora=timezone.now()
        a=Atividade.objects.create(titulo="Evento",descricao="Teste",data_inicio=agora,data_fim=agora+timedelta(days=3),inscricoes_fim=agora+timedelta(days=1),formulario_avaliacao=v)
        i=Inscricao.objects.create(atividade=a,usuario=self.user)
        t=Trabalho.objects.create(inscricao=i,titulo="Trabalho")
        d=DesignacaoAvaliacao.objects.create(trabalho=t,avaliador=self.user,prazo=agora+timedelta(days=1))
        self.client.force_login(self.user)
        url=reverse("preencher_avaliacao",args=[d.pk])
        self.assertEqual(self.client.get(url).status_code,200)
        self.client.post(url,{"acao":"concluir"})
        self.assertEqual(Avaliacao.objects.get(designacao=d).status,"rascunho")
        self.client.post(url,{"acao":"concluir","din-avaliacao-parecer":"Aprovado"})
        resultado=Avaliacao.objects.get(designacao=d)
        self.assertEqual(resultado.status,"concluida")
        self.assertEqual(resultado.resposta_formulario.itens.get(chave="parecer").valor,"Aprovado")
        self.client.post(url,{"acao":"concluir","din-avaliacao-parecer":"Alterado"})
        self.assertEqual(resultado.resposta_formulario.itens.get(chave="parecer").valor,"Aprovado")
    def test_previa_nao_salva_respostas(self):
        self.client.force_login(self.user)
        r=self.client.get(reverse("formularios_visualizar",args=[self.versao.pk]))
        self.assertEqual(r.status_code,200)
        self.assertEqual(self.versao.respostas.count(),0)

    def test_admin_registra_modelos_e_exibe_formularios(self):
        from django.contrib import admin
        from .models import RespostaFormulario, RespostaItem, ArquivoResposta
        for model in (Formulario, VersaoFormulario, RespostaFormulario, RespostaItem, ArquivoResposta):
            self.assertTrue(admin.site.is_registered(model))
        self.client.force_login(self.user)
        response = self.client.get(reverse("admin:formularios_formulario_changelist"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Inscrição")
        response = self.client.get(reverse("admin:formularios_versaoformulario_change", args=[self.versao.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'name="estrutura"')

    def test_acesso_menu_coerente_com_construtor(self):
        from types import SimpleNamespace
        from django.contrib.auth.models import Permission
        from core.menu import forms_management_access
        user = get_user_model().objects.create_user(username="consulta")
        self.assertFalse(forms_management_access(SimpleNamespace(user=user)))
        user.user_permissions.add(Permission.objects.get(codename="change_atividade", content_type__app_label="core"))
        user = get_user_model().objects.get(pk=user.pk)
        self.assertTrue(forms_management_access(SimpleNamespace(user=user)))
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse("formularios_lista")).status_code, 200)

    def test_envio_imagem_e_download(self):
        from io import BytesIO
        from tempfile import TemporaryDirectory
        from PIL import Image
        from django.test import override_settings
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.client.force_login(self.user)
        with TemporaryDirectory() as pasta, override_settings(MEDIA_ROOT=pasta):
            stream=BytesIO()
            Image.new("RGB",(2,2),"red").save(stream,format="PNG")
            r=self.client.post(reverse("formularios_enviar_imagem"),{"imagem":SimpleUploadedFile("teste.png",stream.getvalue(),content_type="image/png")})
            self.assertEqual(r.status_code,200)
            data=r.json()
            estrutura=[{"chave":"foto","tipo":"imagem","titulo":"Ilustração","imagem_id":data["id"],"permitir_download":True}]
            v=VersaoFormulario.objects.create(formulario=self.formulario,numero=2,publicada=True,estrutura=estrutura)
            response=self.client.get(data["url"]+"?baixar=1")
            self.assertEqual(response.status_code,200)
            self.assertIn("attachment",response["Content-Disposition"])
            response.close()
            bad=self.client.post(reverse("formularios_enviar_imagem"),{"imagem":SimpleUploadedFile("falso.png",b"nao e imagem")})
            self.assertEqual(bad.status_code,400)

    def test_imagem_sem_arquivo_pede_envio_em_vez_de_url(self):
        from .schema import validar_estrutura
        with self.assertRaisesMessage(ValidationError, "Selecione uma imagem"):
            validar_estrutura([{"chave":"foto","tipo":"imagem","titulo":"Foto"}])

    def test_upload_sem_tabela_retorna_json_explicativo(self):
        from unittest.mock import patch
        from io import BytesIO
        from PIL import Image
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.client.force_login(self.user)
        stream=BytesIO()
        Image.new("RGB",(2,2)).save(stream,format="PNG")
        with patch("django.db.backends.sqlite3.introspection.DatabaseIntrospection.table_names", return_value=[]):
            r=self.client.post(reverse("formularios_enviar_imagem"),{"imagem":SimpleUploadedFile("foto.png",stream.getvalue(),content_type="image/png")})
        self.assertEqual(r.status_code,503)
        self.assertIn("migrate",r.json()["erro"])

    def test_inscricao_exibe_etapa_personalizada_apenas_quando_configurada(self):
        from datetime import timedelta
        from django.utils import timezone
        from core.models import Atividade
        agora=timezone.now()
        atividade=Atividade.objects.create(titulo="Evento",descricao="Teste",data_inicio=agora+timedelta(days=2),data_fim=agora+timedelta(days=3),inscricoes_fim=agora+timedelta(days=1),vagas=10,formulario_inscricao=self.versao)
        self.client.force_login(self.user)
        url=reverse("atividade_inscricao",args=[atividade.pk])
        response=self.client.get(url)
        self.assertEqual(response.status_code,200)
        self.assertContains(response,'data-registration-step="formulario"')
        html=response.content.decode()
        self.assertGreater(html.index('name="din-inscricao-nome"'),html.index('id="formulario-pane"'))
        atividade.formulario_inscricao=None
        atividade.save(update_fields=["formulario_inscricao"])
        self.assertNotContains(self.client.get(url),'data-registration-step="formulario"')

    def test_vagas_por_modalidade_nao_inverte_online_e_presencial(self):
        import json
        from datetime import timedelta
        from django.utils import timezone
        from core.models import Atividade, Inscricao
        from core.forms.atividade_form import ParticipacaoInscricaoForm
        agora=timezone.now()
        a=Atividade.objects.create(titulo="Vagas",descricao="Teste",modalidade="ambas",vagas=1,vagas_online=10,data_inicio=agora,data_fim=agora+timedelta(days=2),inscricoes_fim=agora+timedelta(days=1))
        inscricao=Inscricao.objects.create(atividade=a,usuario=self.user,modalidade="presencial")
        f=ParticipacaoInscricaoForm(atividade=a)
        self.assertEqual(json.loads(f.fields["modalidade_inscricao"].widget.attrs["data-vagas-modalidades"]),{"online":10,"presencial":0})
        self.assertEqual(f.modalidades_lotadas,["presencial"])
        proprio=ParticipacaoInscricaoForm(atividade=a,inscricao=inscricao)
        self.assertNotIn("presencial",proprio.modalidades_lotadas)
        a.vagas=10
        a.vagas_online=0
        a.save()
        self.assertEqual(ParticipacaoInscricaoForm(atividade=a).modalidades_lotadas,["online"])

    def test_submissao_personalizada_dispensa_campos_antigos(self):
        from datetime import timedelta
        from types import SimpleNamespace
        from unittest.mock import Mock
        from django.utils import timezone
        from core.models import Atividade, Inscricao, Trabalho
        from core.views.atividade import _salvar_trabalho
        from .forms import FormularioDinamico
        f=Formulario.objects.create(titulo="Submissão",tipo="submissao",criado_por=self.user)
        v=VersaoFormulario.objects.create(formulario=f,publicada=True,estrutura=[{"chave":"titulo","tipo":"texto_curto","titulo":"Título do trabalho","obrigatoria":True}])
        agora=timezone.now()
        a=Atividade.objects.create(titulo="Evento",descricao="Teste",permite_submissao=True,formulario_submissao=v,vagas=10,data_inicio=agora,data_fim=agora+timedelta(days=3),inscricoes_fim=agora+timedelta(days=1),submissoes_fim=agora+timedelta(days=1))
        i=Inscricao.objects.create(atividade=a,usuario=self.user)
        dinamico=FormularioDinamico({"titulo":"Meu trabalho"},versao=v)
        self.assertTrue(dinamico.is_valid())
        from core.forms.atividade_form import TrabalhoSubmissaoForm
        termos=TrabalhoSubmissaoForm({},instance=Trabalho())
        self.assertTrue(termos.is_valid(),termos.errors)
        _salvar_trabalho(i,SimpleNamespace(dinamico_submissao=dinamico,trabalho=termos))
        t=Trabalho.objects.get(inscricao=i)
        self.assertEqual(t.titulo,"Meu trabalho")
        self.assertIsNotNone(t.resposta_formulario_id)
        self.assertFalse(t.arquivo)
        self.assertIsNone(t.termos_aceitos_em)
        self.assertEqual(t.versao_termos, "")
        self.assertFalse(t.aceitou_termo_relato)
        self.assertFalse(t.aceitou_termo_cessao)
        self.assertFalse(t.aceitou_originalidade)
        self.client.force_login(self.user)
        response=self.client.get(reverse("atividade_inscricao",args=[a.pk]))
        self.assertContains(response,'name="din-submissao-titulo"')
        self.assertNotContains(response,'name="trabalho-titulo"')
        self.assertNotContains(response,'name="trabalho-arquivo"')
        self.assertNotContains(response,'Autores e coautores')
        self.assertNotContains(response, 'name="trabalho-aceitou_originalidade"')
        self.assertNotContains(response, 'name="trabalho-aceitou_termo_relato"')
        self.assertNotContains(response, 'Termos e declarações')
        self.assertNotContains(response, 'SOBRE O USO DE INTELIGÊNCIA ARTIFICIAL')
        self.assertNotContains(response,'name="coautor-TOTAL_FORMS"')
        self.assertNotContains(response, 'id="coauthor-search"')
        a.formulario_submissao=None
        a.save(update_fields=["formulario_submissao"])
        # A new participant has no pinned response and sees the missing-form notice.
        outro=get_user_model().objects.create_user(username="participante-novo")
        self.client.force_login(outro)
        response=self.client.get(reverse("atividade_inscricao",args=[a.pk]))
        self.assertContains(response,"Nenhum formulário foi cadastrado.")
        self.assertNotContains(response,"Autores e coautores")
        self.assertNotContains(response,'name="trabalho-titulo"')

    def test_submissao_valida_somente_formulario_selecionado_sem_coautores(self):
        from unittest.mock import Mock
        from core.forms.atividade_form import TrabalhoSubmissaoForm
        from core.views.atividade import FormulariosInscricao
        versao = VersaoFormulario.objects.create(
            formulario=self.formulario, numero=2, publicada=True,
            estrutura=[{"chave": "titulo", "tipo": "texto_curto", "titulo": "Título", "obrigatoria": True}],
        )
        perfil = Mock()
        perfil.is_valid.return_value = True
        formularios = FormulariosInscricao(
            usuario=perfil, dados_pessoais=perfil, endereco=perfil, formacoes=perfil,
            trabalho=TrabalhoSubmissaoForm({}), municipios=None, evidencias=None,
            dinamico_inscricao=perfil,
            dinamico_submissao=FormularioDinamico({}, versao=versao),
        )
        self.assertFalse(formularios.validar("submeter"))
        formularios.dinamico_submissao = FormularioDinamico({"titulo": "Meu trabalho"}, versao=versao)
        self.assertTrue(formularios.validar("submeter"))
        self.assertNotIn("coautor_formset", formularios.contexto_template())

    def test_submissao_sem_termos_fixos_e_configuracao_sem_prazo_separado(self):
        from core.forms.atividade_form import TrabalhoSubmissaoForm, AtividadeForm
        self.assertTrue(TrabalhoSubmissaoForm({}).is_valid())
        self.assertEqual(list(TrabalhoSubmissaoForm().fields), [])
        form=AtividadeForm()
        self.assertNotIn("modelo_submissao",form.fields)
        self.assertNotIn("submissoes_fim",form.fields)
        self.assertIn("formulario_submissao",form.fields)
        self.assertIn("formulario_avaliacao",form.fields)

    def test_exclusao_sem_respostas_e_sem_inscricoes(self):
        self.client.force_login(self.user)
        url=reverse("formularios_excluir",args=[self.formulario.pk])
        self.assertEqual(self.client.get(url).status_code,200)
        self.assertTrue(Formulario.objects.filter(pk=self.formulario.pk).exists())
        self.assertEqual(self.client.post(url).status_code,302)
        self.assertFalse(Formulario.objects.filter(pk=self.formulario.pk).exists())

    def test_exclusao_bloqueia_respostas(self):
        from .models import RespostaFormulario
        RespostaFormulario.objects.create(versao=self.versao,respondente=self.user)
        self.client.force_login(self.user)
        self.client.post(reverse("formularios_excluir",args=[self.formulario.pk]))
        self.assertTrue(Formulario.objects.filter(pk=self.formulario.pk).exists())

    def test_exclusao_bloqueia_inscricao_sem_resposta_e_desvincula_sem_inscritos(self):
        from datetime import timedelta
        from django.utils import timezone
        from core.models import Atividade, Inscricao
        agora=timezone.now()
        a=Atividade.objects.create(titulo="Evento",descricao="Teste",data_inicio=agora,data_fim=agora+timedelta(days=2),inscricoes_fim=agora+timedelta(days=1),formulario_submissao=self.versao)
        inscricao=Inscricao.objects.create(atividade=a,usuario=self.user)
        self.client.force_login(self.user)
        url=reverse("formularios_excluir",args=[self.formulario.pk])
        self.client.post(url)
        self.assertTrue(Formulario.objects.filter(pk=self.formulario.pk).exists())
        inscricao.delete()
        self.client.post(url)
        a.refresh_from_db()
        self.assertIsNone(a.formulario_submissao_id)
        self.assertFalse(Formulario.objects.filter(pk=self.formulario.pk).exists())


class TemplatesPadraoTests(TestCase):
    def setUp(self):
        from importlib import import_module
        self.migration = import_module("formularios.migrations.0003_templates_padrao")
        self.user = get_user_model().objects.create_superuser(
            username="gestor_templates", password="teste", email="templates@example.org")
        self.client.force_login(self.user)

    def test_migration_cria_templates_validos_e_nao_sobrescreve(self):
        from django.apps import apps
        from django.db import connection
        from .schema import validar_estrutura
        from types import SimpleNamespace
        editor = SimpleNamespace(connection=connection)
        self.migration.criar_templates(apps, editor)
        modelos = Formulario.objects.filter(criado_por__username="__templates_formularios__")
        self.assertEqual(set(modelos.values_list("titulo", flat=True)),
                         {"Template Inscrição", "Template Submisão", "Template Avaliação"})
        for modelo in modelos:
            versao = modelo.versoes.get(numero=1)
            self.assertTrue(versao.publicada)
            validar_estrutura(versao.estrutura)
            self.assertTrue(FormularioDinamico(versao=versao).fields)
        self.assertFalse(modelos.first().criado_por.is_active)
        self.migration.criar_templates(apps, editor)
        self.assertEqual(modelos.count(), 3)
        self.assertEqual(VersaoFormulario.objects.filter(formulario__in=modelos).count(), 3)

    def test_carregar_e_salvar_template_cria_copia(self):
        import json
        modelo = VersaoFormulario.objects.get(formulario__titulo="Template Avaliação")
        url = reverse("formularios_criar")
        response = self.client.get(url, {"template": modelo.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["estrutura"], modelo.estrutura)
        self.assertEqual(response.context["form"].initial["tipo"], "avaliacao")
        self.assertContains(response, "Template Inscrição")
        response = self.client.post(url, {
            "titulo": "Avaliação do evento", "tipo": "avaliacao", "descricao": "",
            "estrutura": json.dumps(modelo.estrutura), "acao": "publicar",
        })
        self.assertEqual(response.status_code, 302)
        copia = Formulario.objects.get(titulo="Avaliação do evento")
        self.assertEqual(copia.criado_por, self.user)
        self.assertEqual(copia.versoes.get().estrutura, modelo.estrutura)
        self.assertNotEqual(copia.pk, modelo.formulario_id)
        self.assertEqual(modelo.formulario.versoes.count(), 1)
