from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import Client, TestCase
from django.urls import reverse

from django.contrib.auth.hashers import make_password
from django.utils import timezone
from core.models import Atividade, Inscricao

EVENT_PASSWORD = "AcessoEvento#2027"


User = get_user_model()


class EducatorPasswordResetTests(TestCase):
    def setUp(self):
        now = timezone.now()
        self.event = Atividade.objects.create(
            titulo="Encontro EJA", data_inicio=now, data_fim=now, inscricoes_fim=now,
            senha_padrao_evento=make_password(EVENT_PASSWORD),
        )
        self.event.definir_senha_padrao(EVENT_PASSWORD)
        self.event.save(update_fields=("senha_padrao_evento", "senha_padrao_evento_criptografada"))
        self.manager = User.objects.create_user(username="gestor", password="SenhaGestor2026!")
        self.manager.user_permissions.add(Permission.objects.get(codename="change_educador"))
        self.educator = User.objects.create_user(username="52998224725", password="SenhaAnterior2026!")
        self.url = reverse("educator_password_reset", args=(self.educator.educador.pk,))
        self.client.force_login(self.manager)

    def test_reset_changes_only_selected_account_and_requires_new_password(self):
        response = self.client.post(self.url, {"evento": self.event.pk})
        self.assertRedirects(response, reverse("educator_model_list"))
        self.educator.refresh_from_db()
        self.manager.refresh_from_db()
        self.assertTrue(self.educator.check_password(EVENT_PASSWORD))
        self.assertFalse(self.educator.check_password("SenhaAnterior2026!"))
        self.assertTrue(self.manager.check_password("SenhaGestor2026!"))
        self.client.logout()
        response = self.client.post(
            reverse("accounts:signin"),
            {"username": self.educator.username, "password": EVENT_PASSWORD},
        )
        self.assertRedirects(response, reverse("accounts:change_initial_password"))
        self.assertRedirects(self.client.get(reverse("dashboard")), reverse("accounts:change_initial_password"))

        change = reverse("accounts:change_initial_password")
        for password in (EVENT_PASSWORD, "NovaIndividual#987"):
            response = self.client.post(change, {"new_password1": password, "new_password2": password})
            self.assertEqual(response.status_code, 200 if password == EVENT_PASSWORD else 302)
        self.educator.refresh_from_db()
        self.assertFalse(self.educator.educador.deve_trocar_senha)
        self.assertTrue(self.educator.check_password("NovaIndividual#987"))

    def test_invalid_event_preserves_password(self):
        for data in ({}, {"evento": "abc"}, {"evento": 999999}):
            self.client.post(self.url, data)
        Atividade.objects.filter(pk=self.event.pk).update(senha_padrao_evento="")
        self.client.post(self.url, {"evento": self.event.pk})
        response = self.client.get(reverse("educator_model_list"))
        self.assertContains(response, f'<option value="{self.event.pk}" disabled>')
        self.educator.refresh_from_db()
        self.assertTrue(self.educator.check_password("SenhaAnterior2026!"))

    def test_reset_with_event_outside_educator_enrollment(self):
        Inscricao.objects.create(atividade=self.event, usuario=self.educator, modalidade="presencial")
        now = timezone.now()
        other = Atividade.objects.create(
            titulo="Outro encontro", data_inicio=now, data_fim=now, inscricoes_fim=now,
            ativo=False, senha_padrao_evento=make_password("OutroEvento#2027"),
        )
        response = self.client.get(reverse("educator_model_list"))
        self.assertContains(response, self.event.titulo)
        self.assertContains(response, other.titulo)
        self.client.post(self.url, {"evento": other.pk})
        self.educator.refresh_from_db()
        self.assertTrue(self.educator.check_password("OutroEvento#2027"))
        self.assertFalse(other.inscricoes.exists())

    def test_get_does_not_change_password(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.educator.refresh_from_db()
        self.assertTrue(self.educator.check_password("SenhaAnterior2026!"))

    def test_anonymous_request_requires_login(self):
        self.client.logout()
        self.assertRedirects(self.client.post(self.url, {"evento": self.event.pk}), f"{reverse('accounts:signin')}?next={self.url}")
        self.educator.refresh_from_db()
        self.assertTrue(self.educator.check_password("SenhaAnterior2026!"))

    def test_view_permission_does_not_allow_reset_or_display_button(self):
        self.manager.user_permissions.clear()
        self.manager.user_permissions.add(Permission.objects.get(codename="view_educador"))
        self.assertEqual(self.client.post(self.url, {"evento": self.event.pk}).status_code, 403)
        response = self.client.get(reverse("educator_model_list"))
        self.assertNotContains(response, self.url)
        self.assertNotContains(response, EVENT_PASSWORD)
        self.educator.refresh_from_db()
        self.assertTrue(self.educator.check_password("SenhaAnterior2026!"))

    def test_change_permission_displays_button(self):
        response = self.client.get(reverse("educator_model_list"))
        self.assertContains(response, self.url)
        self.assertContains(response, "Redefinir senha")
        self.assertContains(response, self.event.titulo)
        self.assertNotContains(response, self.event.senha_padrao_evento)
        self.assertContains(response, EVENT_PASSWORD)
        self.assertNotContains(response, self.event.senha_padrao_evento_criptografada)
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertEqual(response.context["senhas_eventos"][str(self.event.pk)], EVENT_PASSWORD)

    def test_reset_requires_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.manager)
        self.assertEqual(client.post(self.url).status_code, 403)
        self.educator.refresh_from_db()
        self.assertTrue(self.educator.check_password("SenhaAnterior2026!"))

    def test_only_superuser_can_reset_privileged_account(self):
        for field in ("is_staff", "is_superuser"):
            with self.subTest(field=field):
                setattr(self.educator, field, True)
                self.educator.save(update_fields=(field,))
                self.assertEqual(self.client.post(self.url, {"evento": self.event.pk}).status_code, 403)
                self.assertNotContains(self.client.get(reverse("educator_model_list")), self.url)
                setattr(self.educator, field, False)
                self.educator.save(update_fields=(field,))
        self.educator.refresh_from_db()
        self.assertTrue(self.educator.check_password("SenhaAnterior2026!"))
        self.manager.is_superuser = True
        self.manager.save(update_fields=("is_superuser",))
        self.educator.is_superuser = True
        self.educator.save(update_fields=("is_superuser",))
        self.assertRedirects(self.client.post(self.url, {"evento": self.event.pk}), reverse("educator_model_list"))
        self.educator.refresh_from_db()
        self.assertTrue(self.educator.check_password(EVENT_PASSWORD))

    def test_unknown_educator_returns_not_found(self):
        url = reverse("educator_password_reset", args=(999999,))
        self.assertEqual(self.client.post(url).status_code, 404)

    def test_legacy_password_is_unavailable_for_display(self):
        self.event.senha_padrao_evento_criptografada = ""
        self.event.save(update_fields=("senha_padrao_evento_criptografada",))
        response = self.client.get(reverse("educator_model_list"))
        self.assertEqual(response.context["senhas_eventos"][str(self.event.pk)], "")
        self.assertNotContains(response, EVENT_PASSWORD)

    def test_changed_hash_does_not_display_stale_password(self):
        self.event.senha_padrao_evento = make_password("OutraSenha#2027")
        self.event.save(update_fields=("senha_padrao_evento",))
        response = self.client.get(reverse("educator_model_list"))
        self.assertEqual(response.context["senhas_eventos"][str(self.event.pk)], "")
        self.assertNotContains(response, EVENT_PASSWORD)

    def test_password_copy_is_encrypted_and_survives_reload(self):
        self.event.refresh_from_db()
        self.assertNotIn(EVENT_PASSWORD, self.event.senha_padrao_evento_criptografada)
        self.assertEqual(self.event.senha_padrao_evento_visivel, EVENT_PASSWORD)
