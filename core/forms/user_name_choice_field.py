from django import forms


class UserNameChoiceField(forms.ModelChoiceField):
    """Exibe o nome do usuário sem expor seu CPF usado como login."""

    def label_from_instance(self, usuario):
        return usuario.get_full_name().strip() or usuario.email or f"Usuário #{usuario.pk}"


class EquipeUserChoiceField(UserNameChoiceField):
    def label_from_instance(self, usuario):
        educador = getattr(usuario, "educador", None)
        nome = (educador.nome_completo if educador else "") or super().label_from_instance(usuario)
        return f"{nome} - {usuario.email}" if usuario.email else nome
