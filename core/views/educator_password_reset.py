from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from ..access_profiles import can_reset_educator_password
from ..models import Atividade, Educador


@login_required
@permission_required("core.change_educador", raise_exception=True)
@require_POST
@transaction.atomic
def educator_password_reset(request, pk):
    """Redefine a senha da conta vinculada ao educador selecionado."""
    educador = get_object_or_404(Educador.objects.select_related("usuario"), pk=pk)
    usuario = educador.usuario
    if not can_reset_educator_password(request.user, usuario):
        raise PermissionDenied

    try:
        eventos = Atividade.eventos_para_redefinicao().exclude(senha_padrao_evento="")
        evento = forms.ModelChoiceField(queryset=eventos).clean(request.POST.get("evento"))
    except forms.ValidationError:
        messages.error(request, "Selecione um evento com senha configurada.")
        return redirect("educator_model_list")

    # O evento já armazena um hash compatível com a autenticação do Django.
    usuario.password = evento.senha_padrao_evento
    usuario.save(update_fields=("password",))
    educador.deve_trocar_senha = True
    educador.save(update_fields=("deve_trocar_senha",))
    messages.success(
        request,
        f"Senha de {educador} redefinida para o evento {evento.titulo}. "
        "O educador deverá criar uma nova senha ao entrar.",
    )
    return redirect("educator_model_list")
