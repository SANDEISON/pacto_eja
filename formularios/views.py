import json
from django import forms
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import ValidationError, PermissionDenied
from django.db import transaction
from django.db.models import Max
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from .models import Formulario, VersaoFormulario, ArquivoResposta
from .schema import TIPOS, validar_estrutura


class EditorForm(forms.ModelForm):
    class Meta:
        model = Formulario
        fields = ("titulo", "descricao", "tipo")
        widgets = {
            "titulo": forms.TextInput(attrs={"placeholder": "Ex.: Inscrição no Seminário EJA", "class": "form-control"}),
            "descricao": forms.Textarea(attrs={"rows": 3, "placeholder": "Explique o objetivo do formulário…", "class": "form-control"}),
            "tipo": forms.Select(attrs={"class": "form-select"}),
        }


@login_required
@permission_required("core.change_atividade", raise_exception=True)
def lista(request):
    from django.db.models import Count, Q, Exists, OuterRef
    from core.models import Atividade
    formularios = Formulario.objects.prefetch_related("versoes").annotate(
        total_respostas=Count("versoes__respostas", distinct=True),
        total_publicadas=Count("versoes", filter=Q(versoes__publicada=True), distinct=True),
    ).order_by("titulo")
    vinculadas = Atividade.objects.filter(
        Q(formulario_inscricao__formulario_id=OuterRef("pk")) |
        Q(formulario_submissao__formulario_id=OuterRef("pk")) |
        Q(formulario_avaliacao__formulario_id=OuterRef("pk")),
        inscricoes__isnull=False,
    )
    formularios = formularios.annotate(tem_inscricoes=Exists(vinculadas))
    resumo = {"total": formularios.count(), "publicados": formularios.filter(total_publicadas__gt=0).count()}
    busca = request.GET.get("q", "").strip()[:200]
    tipo = request.GET.get("tipo", "")
    if busca:
        formularios = formularios.filter(Q(titulo__icontains=busca) | Q(descricao__icontains=busca))
    if tipo in Formulario.Tipo.values:
        formularios = formularios.filter(tipo=tipo)
    return render(request, "formularios/lista.html", {"formularios": formularios, "resumo": resumo,
                  "busca": busca, "tipo_selecionado": tipo, "tipos": Formulario.Tipo.choices})


@login_required
@permission_required("core.change_atividade", raise_exception=True)
@transaction.atomic
def editor(request, pk=None):
    formulario = get_object_or_404(Formulario.objects.select_for_update(), pk=pk) if pk else Formulario()
    ultima = formulario.versoes.order_by("-numero").first() if pk else None
    estrutura = ultima.estrutura if ultima else []
    modelos = VersaoFormulario.objects.filter(
        publicada=True, formulario__criado_por__username="__templates_formularios__",
    ).select_related("formulario").order_by("formulario__titulo", "-numero")
    initial = {}
    if not pk and request.method == "GET" and request.GET.get("template"):
        modelo = get_object_or_404(modelos, pk=request.GET["template"])
        estrutura = modelo.estrutura
        initial = {"titulo": modelo.formulario.titulo, "descricao": modelo.formulario.descricao,
                   "tipo": modelo.formulario.tipo}
    form = EditorForm(request.POST or None, instance=formulario, initial=initial)
    erro = None
    if request.method == "POST" and form.is_valid():
        try:
            estrutura = json.loads(request.POST.get("estrutura", "[]"))
            validar_estrutura(estrutura)
            if pk and formulario.versoes.filter(publicada=True).exists():
                original = Formulario.objects.get(pk=pk)
                if original.tipo != form.cleaned_data["tipo"]:
                    raise ValidationError("O tipo não pode mudar após a publicação.")
            formulario = form.save(commit=False)
            if not pk:
                formulario.criado_por = request.user
            formulario.save()
            if not ultima or ultima.publicada:
                ultima = VersaoFormulario(formulario=formulario, numero=(ultima.numero + 1 if ultima else 1))
            ultima.estrutura = estrutura
            ultima.publicada = request.POST.get("acao") == "publicar"
            ultima.save()
            return redirect("formularios_lista")
        except (ValueError, ValidationError) as exc:
            erro = "; ".join(exc.messages) if isinstance(exc, ValidationError) else "Estrutura inválida."
    fontes = VersaoFormulario.objects.filter(publicada=True).select_related("formulario")
    return render(request, "formularios/editor.html", {"modelos": modelos if not pk else [], "form": form, "estrutura": estrutura, "tipos": TIPOS, "erro": erro, "fontes": [{"titulo": str(v), "estrutura": v.estrutura} for v in fontes]})


@login_required
@permission_required("core.change_atividade", raise_exception=True)
def respostas(request, pk):
    formulario = get_object_or_404(Formulario, pk=pk)
    registros = formulario.versoes.all()
    from .models import RespostaFormulario
    return render(request, "formularios/respostas.html", {"formulario": formulario, "respostas": RespostaFormulario.objects.filter(versao__in=registros).select_related("respondente", "versao").prefetch_related("itens__anexo")})


@login_required
def arquivo(request, pk):
    anexo = get_object_or_404(ArquivoResposta.objects.select_related("item__resposta"), pk=pk)
    resposta = anexo.item.resposta
    avaliador_designado = False
    trabalho = getattr(resposta, "trabalho", None)
    if trabalho:
        avaliador_designado = trabalho.designacoes_avaliacao.filter(avaliador=request.user).exists()
    if resposta.respondente_id != request.user.pk and not request.user.has_perm("core.change_atividade") and not avaliador_designado:
        raise PermissionDenied
    return FileResponse(anexo.arquivo.open("rb"), as_attachment=True)


@login_required
@permission_required("core.change_atividade", raise_exception=True)
def visualizar(request, pk):
    from .forms import FormularioDinamico
    versao = get_object_or_404(VersaoFormulario, pk=pk)
    dinamico = FormularioDinamico(request.POST if request.method == "POST" else None,
                                 request.FILES if request.method == "POST" else None,
                                 versao=versao, prefix="previa")
    valido = dinamico.is_valid() if request.method == "POST" else None
    return render(request, "formularios/visualizar.html", {"dinamico": dinamico, "valido": valido})


@login_required
@permission_required("core.change_atividade", raise_exception=True)
def enviar_imagem(request):
    from django.http import JsonResponse
    from django.urls import reverse
    from uuid import uuid4
    from .models import ImagemFormulario
    if request.method != "POST":
        return JsonResponse({"erro": "Método inválido."}, status=405)
    upload = request.FILES.get("imagem")
    if not upload or upload.size > 5 * 1024 * 1024:
        return JsonResponse({"erro": "Selecione uma imagem de até 5 MB."}, status=400)
    try:
        from PIL import Image
        image = Image.open(upload)
        formato = image.format
        image.verify()
        if formato not in {"JPEG", "PNG", "WEBP"}:
            raise ValueError()
        upload.seek(0)
    except Exception:
        return JsonResponse({"erro": "Envie uma imagem JPG, PNG ou WebP válida."}, status=400)
    upload.name = str(uuid4()) + {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}[formato]
    from django.db import DatabaseError, connections, transaction
    import logging
    logger = logging.getLogger(__name__)
    try:
        tabelas = connections["default"].introspection.table_names()
        if ImagemFormulario._meta.db_table not in tabelas:
            return JsonResponse({"erro": "O banco ainda não está preparado para imagens. Execute python manage.py migrate no servidor e tente novamente."}, status=503)
        with transaction.atomic():
            imagem = ImagemFormulario.objects.create(arquivo=upload, enviada_por=request.user)
    except DatabaseError:
        logger.exception("Falha de banco ao enviar imagem de formulário")
        return JsonResponse({"erro": "Não foi possível salvar a imagem no banco. Verifique a conexão e as migrações do servidor."}, status=503)
    except OSError:
        logger.exception("Falha de armazenamento ao enviar imagem de formulário")
        return JsonResponse({"erro": "Não foi possível gravar a imagem. Verifique as permissões e o espaço da pasta de mídia no servidor."}, status=503)
    return JsonResponse({"id": imagem.pk, "url": reverse("formularios_imagem", args=[imagem.pk])})


@login_required
def imagem(request, pk):
    from .models import ImagemFormulario
    obj = get_object_or_404(ImagemFormulario, pk=pk)
    download = request.GET.get("baixar") == "1"
    if download and not request.user.has_perm("core.change_atividade"):
        permitido = any(item.get("imagem_id") == pk and item.get("permitir_download") for v in VersaoFormulario.objects.filter(publicada=True) for item in v.estrutura)
        if not permitido:
            raise PermissionDenied
    response = FileResponse(obj.arquivo.open("rb"), as_attachment=download)
    response["X-Content-Type-Options"] = "nosniff"
    return response


@login_required
@permission_required("core.change_atividade", raise_exception=True)
@transaction.atomic
def excluir(request, pk):
    from django.contrib import messages
    from django.db.models import Q
    from django.db.models.deletion import ProtectedError
    from core.models import Atividade, Inscricao
    formulario = get_object_or_404(Formulario.objects.select_for_update(), pk=pk)
    versoes = list(formulario.versoes.select_for_update().values_list("pk", flat=True))
    atividades = list(Atividade.objects.select_for_update().filter(
        Q(formulario_inscricao_id__in=versoes) | Q(formulario_submissao_id__in=versoes) | Q(formulario_avaliacao_id__in=versoes)
    ).order_by("pk"))
    bloqueado = formulario.versoes.filter(respostas__isnull=False).exists() or Inscricao.objects.filter(atividade_id__in=[a.pk for a in atividades]).exists()
    if request.method == "POST":
        if bloqueado:
            messages.error(request, "Este formulário não pode ser excluído porque possui respostas ou está vinculado a uma atividade com inscrições.")
            return redirect("formularios_lista")
        try:
            with transaction.atomic():
                for atividade in atividades:
                    campos = []
                    for nome in ("formulario_inscricao", "formulario_submissao", "formulario_avaliacao"):
                        if getattr(atividade, nome + "_id") in versoes:
                            setattr(atividade, nome, None)
                            campos.append(nome)
                    if campos:
                        atividade.save(update_fields=campos)
                formulario.versoes.all().delete()
                formulario.delete()
        except ProtectedError:
            messages.error(request, "O formulário passou a ser utilizado e não pode ser excluído.")
        else:
            messages.success(request, "Formulário excluído com sucesso.")
        return redirect("formularios_lista")
    if request.method != "GET":
        from django.http import HttpResponseNotAllowed
        return HttpResponseNotAllowed(["GET", "POST"])
    return render(request, "formularios/excluir.html", {"formulario": formulario, "bloqueado": bloqueado, "atividades": atividades})
