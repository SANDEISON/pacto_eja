from datetime import timedelta
from django.contrib.auth.models import Permission
from django.urls import reverse
from django.utils import timezone
from django.core.exceptions import ValidationError
from django.test import TestCase
from . import test_avaliacoes as legado
from core.models import AvaliadorEvento, DesignacaoAvaliacao
from core.menu import evaluator_portal_access
from django.test import RequestFactory


class ConvitesAvaliacaoTests(TestCase):
    setUp = legado.AvaliacaoFlowTests.setUp
    criar_trabalho = legado.AvaliacaoFlowTests.criar_trabalho

    def convidar(self):
        return AvaliadorEvento.objects.create(atividade=self.atividade, usuario=self.avaliador, indicado_por=self.admin)

    def test_gestor_indica_e_acompanha_resposta(self):
        self.admin.is_superuser = False
        self.admin.save()
        self.admin.user_permissions.add(Permission.objects.get(codename="change_atividade"))
        self.client.force_login(self.admin)
        url = reverse("avaliadores_evento", args=[self.atividade.pk])
        self.assertEqual(self.client.post(url, {"acao": "convidar", "usuario": self.avaliador.pk}).status_code, 302)
        convite = AvaliadorEvento.objects.get()
        self.assertEqual(convite.status, "pendente")
        self.client.force_login(self.avaliador)
        request = RequestFactory().get("/")
        request.user = self.avaliador
        self.assertTrue(evaluator_portal_access(request))
        self.assertContains(self.client.get(reverse("minhas_avaliacoes")), "Aceitar convite")
        self.client.post(reverse("responder_convite_avaliacao", args=[convite.pk]), {"status": "aceito"})
        convite.refresh_from_db()
        self.assertEqual(convite.status, "aceito")
        self.assertIsNotNone(convite.respondido_em)
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(url), "Aceito")

    def test_somente_convidado_responde_e_resposta_nao_pode_ser_sobrescrita(self):
        convite = self.convidar()
        url = reverse("responder_convite_avaliacao", args=[convite.pk])
        self.client.force_login(self.outro)
        self.assertEqual(self.client.post(url, {"status": "aceito"}).status_code, 404)
        self.client.force_login(self.avaliador)
        self.assertEqual(self.client.get(url).status_code, 405)
        self.client.post(url, {"status": "recusado"})
        self.client.post(url, {"status": "aceito"})
        convite.refresh_from_db()
        self.assertEqual(convite.status, "recusado")

    def test_designacao_exige_aceite_e_funciona_sem_chamada(self):
        convite = self.convidar()
        trabalho = self.criar_trabalho()
        designacao = DesignacaoAvaliacao(trabalho=trabalho, avaliador=self.avaliador, liberada_por=self.admin)
        with self.assertRaises(ValidationError):
            designacao.full_clean()
        convite.status = "aceito"
        convite.save()
        self.chamada.delete()
        self.atividade.avaliacoes_fim = timezone.now() + timedelta(days=5)
        self.atividade.save()
        designacao.full_clean()
        designacao.save()
        self.client.force_login(self.avaliador)
        self.assertEqual(self.client.get(reverse("minhas_avaliacoes")).status_code, 200)
        self.assertEqual(self.client.get(reverse("preencher_avaliacao", args=[designacao.pk])).status_code, 200)

    def test_usuario_sem_permissao_nao_gerencia(self):
        self.client.force_login(self.outro)
        self.assertEqual(self.client.get(reverse("avaliadores_evento", args=[self.atividade.pk])).status_code, 403)

    def test_distribuicao_e_formulario_dinamico_sem_chamada(self):
        from formularios.models import Formulario, VersaoFormulario
        from core.models import Avaliacao
        formulario = Formulario.objects.create(titulo="Parecer do evento", tipo="avaliacao", criado_por=self.admin)
        versao = VersaoFormulario.objects.create(formulario=formulario, publicada=True, estrutura=[{"chave": "parecer", "tipo": "paragrafo", "titulo": "Parecer", "obrigatoria": True}])
        self.atividade.formulario_avaliacao = versao
        self.atividade.avaliacoes_fim = timezone.now() + timedelta(days=5)
        self.atividade.save()
        self.chamada.delete()
        trabalho = self.criar_trabalho()
        convite = self.convidar()
        self.client.force_login(self.admin)
        url = reverse("avaliadores_evento", args=[self.atividade.pk])
        dados = {"acao": "designar", "trabalho": trabalho.pk, "avaliador": convite.pk}
        self.assertEqual(self.client.post(url, dados).status_code, 404)
        convite.status = "aceito"
        convite.save()
        self.assertEqual(self.client.post(url, dados).status_code, 302)
        designacao = DesignacaoAvaliacao.objects.get()
        self.client.force_login(self.avaliador)
        url = reverse("preencher_avaliacao", args=[designacao.pk])
        self.client.post(url, {"acao": "concluir"})
        self.assertEqual(Avaliacao.objects.get().status, "rascunho")
        self.client.post(url, {"acao": "concluir", "din-avaliacao-parecer": "Trabalho aprovado"})
        avaliacao = Avaliacao.objects.get()
        self.assertEqual(avaliacao.status, "concluida")
        self.assertEqual(avaliacao.resposta_formulario.versao_id, versao.pk)
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("avaliadores_evento", args=[self.atividade.pk])), "Concluída")
