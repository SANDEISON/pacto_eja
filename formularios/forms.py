from datetime import date, datetime, time, timedelta
from django import forms
from django.db import transaction
from .models import RespostaFormulario, RespostaItem, ArquivoResposta
from .schema import INFORMATIVOS


class FormularioDinamico(forms.Form):
    def __init__(self, *args, versao=None, resposta=None, finalizar=True, **kwargs):
        super().__init__(*args, **kwargs)
        self.versao, self.resposta, self.finalizar = versao, resposta, finalizar
        self.blocos = []
        self.mapa = {}
        self.ativos = set()
        anteriores = {i.chave: i for i in resposta.itens.select_related("anexo")} if resposta else {}
        destino = None
        for item in versao.estrutura if versao else []:
            tipo, chave = item["tipo"], item["chave"]
            if destino and chave == destino:
                destino = None
            ativo = destino is None
            if tipo == "imagem" and item.get("imagem_id"):
                from django.urls import reverse
                item = dict(item)
                item["url"] = reverse("formularios_imagem", args=[item["imagem_id"]])
            if tipo == "video":
                from urllib.parse import urlparse, parse_qs
                url = urlparse(item.get("url", ""))
                video_id = url.path.strip("/") if url.hostname == "youtu.be" else parse_qs(url.query).get("v", [""])[0]
                import re
                item = dict(item)
                if re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
                    item["embed"] = "https://www.youtube-nocookie.com/embed/" + video_id
            bloco = {"item": item, "campos": [], "ativo": ativo}
            self.blocos.append(bloco)
            if tipo in INFORMATIVOS:
                continue
            nomes = [(chave, item["titulo"])]
            if tipo.startswith("grade_"):
                nomes = [(f"{chave}__{n}", linha) for n, linha in enumerate(item["linhas"])]
            for nome, titulo in nomes:
                params = dict(label=titulo, required=bool(item.get("obrigatoria")) and finalizar and ativo,
                              help_text=item.get("descricao", ""))
                opcoes = [(v, v) for v in item.get("opcoes", [])]
                if tipo in {"multipla_escolha", "grade_multipla_escolha"}:
                    field = forms.ChoiceField(choices=opcoes, widget=forms.RadioSelect, **params)
                elif tipo in {"caixas_selecao", "grade_caixas_selecao"}:
                    field = forms.MultipleChoiceField(choices=opcoes, widget=forms.CheckboxSelectMultiple, **params)
                elif tipo == "lista_suspensa":
                    field = forms.ChoiceField(choices=[("", "Selecione")] + opcoes, **params)
                elif tipo == "escala_linear":
                    field = forms.TypedChoiceField(coerce=int, empty_value=None, choices=[("", "Selecione")] + [(n, str(n)) for n in range(item.get("minimo", 1), item.get("maximo", 5) + 1)], **params)
                elif tipo == "arquivo":
                    field = forms.FileField(**params)
                elif tipo == "data":
                    field = forms.DateTimeField(widget=forms.DateTimeInput(attrs={"type": "datetime-local"}), **params) if item.get("incluir_horario") else forms.DateField(widget=forms.DateInput(attrs={"type": "date"}), **params)
                elif tipo == "horario":
                    field = forms.TimeField(widget=forms.TimeInput(attrs={"type": "time"}), **params)
                elif tipo == "duracao":
                    field = forms.DurationField(help_text="Use HH:MM:SS", **{k:v for k,v in params.items() if k != "help_text"})
                else:
                    formato = item.get("validacao", "")
                    cls = forms.EmailField if formato == "email" else forms.CharField
                    field = cls(max_length=10000 if tipo == "paragrafo" else 500, widget=forms.Textarea if tipo == "paragrafo" else forms.TextInput, **params)
                anterior = anteriores.get(nome)
                if anterior:
                    self.initial[nome] = anterior.anexo.arquivo if tipo == "arquivo" and hasattr(anterior, "anexo") else anterior.valor
                field.widget.attrs["class"] = "form-control" if tipo not in {"multipla_escolha", "caixas_selecao", "grade_multipla_escolha", "grade_caixas_selecao"} else ""
                self.fields[nome] = field
                self.mapa[nome] = item
                bloco["campos"].append(self[nome])
                if ativo:
                    self.ativos.add(nome)
            if ativo and self.is_bound and item.get("destinos"):
                destino = item["destinos"].get(self.data.get(self.add_prefix(chave)))
        if self.is_bound:
            # Ignore all values belonging to skipped sections, including forged POST data.
            for nome in set(self.fields) - self.ativos:
                self.fields[nome].disabled = True
                self.initial.pop(nome, None)

    def clean(self):
        data = super().clean()
        for nome in self.ativos:
            valor = data.get(nome)
            item = self.mapa[nome]
            if valor and item.get("validacao") == "numeros" and not str(valor).isdigit():
                self.add_error(nome, "Informe apenas números.")
            if valor and item["tipo"] == "arquivo" and hasattr(valor, "size"):
                from pathlib import Path
                if valor.size > 10 * 1024 * 1024 or Path(valor.name).suffix.lower() not in {".pdf", ".png", ".jpg", ".jpeg", ".xlsx", ".csv", ".txt", ".docx"}:
                    self.add_error(nome, "Envie PDF, imagem, documento ou planilha de até 10 MB.")
            if isinstance(valor, timedelta) and valor.total_seconds() < 0:
                self.add_error(nome, "A duração não pode ser negativa.")
        return data

    @transaction.atomic
    def salvar(self, usuario):
        if not self.is_valid():
            raise ValueError("Formulário inválido")
        resposta = self.resposta or RespostaFormulario(versao=self.versao, respondente=usuario)
        resposta.enviada = self.finalizar
        resposta.save()
        for nome in self.ativos:
            valor = self.cleaned_data.get(nome)
            if self.mapa[nome]["tipo"] == "arquivo":
                registro, _ = RespostaItem.objects.get_or_create(resposta=resposta, chave=nome)
                if valor and hasattr(valor, "chunks"):
                    ArquivoResposta.objects.update_or_create(item=registro, defaults={"arquivo": valor})
                elif valor is False:
                    ArquivoResposta.objects.filter(item=registro).delete()
            else:
                if isinstance(valor, (date, datetime, time)):
                    valor = valor.isoformat()
                elif isinstance(valor, timedelta):
                    valor = str(valor)
                RespostaItem.objects.update_or_create(resposta=resposta, chave=nome, defaults={"valor": valor})
        resposta.itens.exclude(chave__in=self.ativos).delete()
        return resposta


def formulario_para(objeto, versao, *args, **kwargs):
    resposta = getattr(objeto, "resposta_formulario", None) if objeto else None
    return FormularioDinamico(*args, versao=resposta.versao if resposta else versao, resposta=resposta, **kwargs)
