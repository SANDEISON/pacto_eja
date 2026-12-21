from io import BytesIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.db.models.deletion import ProtectedError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from core.models import Atividade, EquipeEvento, FuncaoEquipe


class EquipeEventoTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_superuser(username="equipe-admin", email="admin@example.com", password="Admin#12345")
        self.user = User.objects.create_user(username="membro", first_name="Ana", last_name="Silva", email="ana@example.com")
        now = timezone.now()
        self.event = Atividade.objects.create(titulo="Encontro EJA", data_inicio=now, data_fim=now, inscricoes_fim=now)
        self.other = Atividade.objects.create(titulo="Outro evento", data_inicio=now, data_fim=now, inscricoes_fim=now)
        self.role = FuncaoEquipe.objects.get(nome="Coordenação")
        self.client.force_login(self.admin)

    def payload(self, **kwargs):
        data = {"atividade": self.event.pk, "usuario": self.user.pk, "funcao": self.role.pk,
            "status": "confirmado", "instituicao": "Universidade", "telefone": "(82) 99999-9999", "observacoes": "Apoio à coordenação"}
        data.update(kwargs)
        return data

    def member(self, **kwargs):
        data = dict(atividade=self.event, usuario=self.user, funcao=self.role, status="confirmado")
        data.update(kwargs)
        return EquipeEvento.objects.create(**data)

    def test_crud_membro_e_funcao(self):
        create = reverse("catalog_create", args=["equipes-eventos"])
        response = self.client.post(create, self.payload())
        self.assertRedirects(response, reverse("event_team_list") + f"?atividade={self.event.pk}")
        membro = EquipeEvento.objects.get(usuario=self.user)
        edit = reverse("catalog_update", args=["equipes-eventos", membro.pk])
        self.assertRedirects(self.client.post(edit, self.payload(status="cancelado")), reverse("event_team_list") + f"?atividade={self.event.pk}")
        membro.refresh_from_db()
        self.assertEqual(membro.status, "cancelado")
        delete = reverse("catalog_delete", args=["equipes-eventos", membro.pk])
        self.assertEqual(self.client.post(delete).status_code, 302)
        self.assertFalse(EquipeEvento.objects.filter(pk=membro.pk).exists())
        response = self.client.post(reverse("catalog_create", args=["funcoes-equipe"]), {"nome": "Recepção", "descricao": "Receber participantes", "ativo": "on"})
        self.assertRedirects(response, reverse("team_role_list"))
        role = FuncaoEquipe.objects.get(nome="Recepção")
        self.client.post(reverse("catalog_update", args=["funcoes-equipe", role.pk]), {"nome": "Recepção geral", "ativo": "on"})
        role.refresh_from_db()
        self.assertEqual(role.nome, "Recepção geral")
        self.client.post(reverse("catalog_delete", args=["funcoes-equipe", role.pk]))
        self.assertFalse(FuncaoEquipe.objects.filter(pk=role.pk).exists())

    def test_bloqueia_duplicidade_permite_outro_evento_ou_funcao(self):
        self.member()
        response = self.client.post(reverse("catalog_create", args=["equipes-eventos"]), self.payload())
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].non_field_errors())
        self.assertEqual(EquipeEvento.objects.count(), 1)
        self.member(atividade=self.other)
        self.member(funcao=FuncaoEquipe.objects.get(nome="Monitoria"))
        self.assertEqual(EquipeEvento.objects.count(), 3)

    def test_funcao_em_uso_protegida(self):
        self.member()
        response = self.client.get(reverse("team_role_list"))
        row = next(row for row in response.context["table_rows"] if row["object"].pk == self.role.pk)
        self.assertTrue(row["delete_blocked"])
        for method in (self.client.get, self.client.post):
            response = method(reverse("catalog_delete", args=["funcoes-equipe", self.role.pk]))
            self.assertEqual(response.status_code, 302)
            self.assertTrue(FuncaoEquipe.objects.filter(pk=self.role.pk).exists())
        with self.assertRaises(ProtectedError):
            self.role.delete()

    def test_evento_com_equipe_nao_e_excluido(self):
        self.member()
        self.assertEqual(self.client.post(reverse("atividade_delete", args=[self.event.pk])).status_code, 302)
        self.assertTrue(Atividade.objects.filter(pk=self.event.pk).exists())

    def test_filtros_combinados_e_busca(self):
        wanted = self.member()
        self.member(atividade=self.other)
        self.member(funcao=FuncaoEquipe.objects.get(nome="Monitoria"), status="cancelado")
        response = self.client.get(reverse("event_team_list"), {"atividade": self.event.pk, "funcao": self.role.pk, "status": "confirmado", "q": "Ana"})
        self.assertEqual(list(response.context["objects"]), [wanted])
        self.assertContains(response, f"?atividade={self.event.pk}")

    def test_formulario_evento_preselecionado_e_funcoes_inativas(self):
        role = FuncaoEquipe.objects.create(nome="Inativa", ativo=False)
        url = reverse("catalog_create", args=["equipes-eventos"])
        form = self.client.get(url, {"atividade": self.event.pk}).context["form"]
        self.assertEqual(str(form.initial["atividade"]), str(self.event.pk))
        self.assertNotIn(role, form.fields["funcao"].queryset)
        membro = self.member(funcao=role)
        form = self.client.get(reverse("catalog_update", args=["equipes-eventos", membro.pk])).context["form"]
        self.assertIn(role, form.fields["funcao"].queryset)

    def test_exportacao_respeita_filtros_e_texto_literal(self):
        self.member(observacoes='=HYPERLINK("https://example.com")', telefone="", instituicao="UFAL")
        self.user.educador.telefone = "82999999999"
        self.user.educador.save()
        self.member(atividade=self.other)
        response = self.client.get(reverse("event_team_export"), {"atividade": self.event.pk, "funcao": self.role.pk, "status": "confirmado", "q": "Ana"})
        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(BytesIO(b"".join(response.streaming_content)))
        sheet = workbook.active
        self.assertEqual(sheet.max_row, 2)
        self.assertEqual(sheet["A2"].value, self.event.titulo)
        self.assertEqual(sheet["B2"].value, "Ana Silva")
        self.assertEqual(sheet["D2"].value, "82999999999")
        self.assertEqual(sheet["H2"].data_type, "s")
        self.assertTrue(sheet["H2"].value.startswith("="))

    def test_filtro_invalido_nao_exporta_toda_base(self):
        self.member()
        self.assertEqual(self.client.get(reverse("event_team_export"), {"atividade": "invalido"}).status_code, 400)
        response = self.client.get(reverse("event_team_list"), {"atividade": "invalido"})
        self.assertEqual(list(response.context["objects"]), [])

    def test_permissoes_separadas(self):
        actor = get_user_model().objects.create_user(username="leitor-equipe")
        self.client.force_login(actor)
        self.assertEqual(self.client.get(reverse("event_team_list")).status_code, 403)
        self.assertEqual(self.client.get(reverse("event_team_export")).status_code, 403)
        actor.user_permissions.add(Permission.objects.get(codename="view_equipeevento"))
        self.assertEqual(self.client.get(reverse("event_team_list")).status_code, 200)
        self.assertEqual(self.client.get(reverse("event_team_export")).status_code, 403)
        self.assertEqual(self.client.post(reverse("catalog_create", args=["equipes-eventos"]), self.payload()).status_code, 403)
        self.assertFalse(EquipeEvento.objects.exists())

    def test_menu_e_acesso_pelo_evento(self):
        response = self.client.get(reverse("atividade_list"))
        self.assertContains(response, "Gerenciar equipe")
        self.assertContains(response, reverse("team_role_list"))
        self.assertContains(response, reverse("event_team_list"))

    def test_perfil_coordenador_gerencia_equipe_sem_editar_funcoes(self):
        actor = get_user_model().objects.create_user(username="coordenador-equipe")
        actor.groups.add(Group.objects.get(name="Coordenador"))
        self.client.force_login(actor)
        self.assertEqual(self.client.get(reverse("event_team_list")).status_code, 200)
        self.assertEqual(self.client.get(reverse("team_role_list")).status_code, 200)
        self.assertEqual(self.client.get(reverse("catalog_create", args=["funcoes-equipe"])).status_code, 403)
        self.assertEqual(self.client.post(reverse("catalog_create", args=["equipes-eventos"]), self.payload()).status_code, 302)

    def test_exportacao_inclui_todas_paginas(self):
        users = [get_user_model().objects.create_user(username=f"pessoa-{i}") for i in range(22)]
        EquipeEvento.objects.bulk_create([EquipeEvento(atividade=self.event, usuario=user, funcao=self.role) for user in users])
        response = self.client.get(reverse("event_team_list"), {"atividade": self.event.pk})
        self.assertEqual(len(response.context["objects"]), 20)
        self.assertContains(response, f"atividade={self.event.pk}&amp;page=2")
        response = self.client.get(reverse("event_team_export"), {"atividade": self.event.pk, "page": "1"})
        sheet = load_workbook(BytesIO(b"".join(response.streaming_content))).active
        self.assertEqual(sheet.max_row, 23)
