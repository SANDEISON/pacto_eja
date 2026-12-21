from . import auth_admin
from .atividade_admin import AtividadeAdmin
from .frequencia_admin import FrequenciaAdmin, ChamadaFrequenciaAdmin
from .cidade_admin import CidadeAdmin
from .cor_raca_admin import CorRacaAdmin
from .curso_certificado_admin import CursoCertificadoAdmin
from .educador_admin import EducadorAdmin
from .educador_escola_admin import EducadorEscolaAdmin
from .endereco_admin import EnderecoAdmin
from .envio_cadastro_educador_admin import EnvioCadastroEducadorAdmin
from .eixo_proposta_admin import EixoPropostaAdmin
from .escola_admin import EscolaAdmin
from .estado_admin import EstadoAdmin
from .formacao_admin import FormacaoAdmin
from .funcao_educador_admin import FuncaoEducadorAdmin
from .inscricao_admin import InscricaoAdmin
from .opcoes_dominio_admin import OpcaoDominioAdmin
from .refeicao_admin import RefeicaoAdmin
from .sala_admin import ProgramacaoSalaAdmin, SalaAdmin, TematicaSalaAdmin

__all__ = [
    "AtividadeAdmin",
    "ChamadaFrequenciaAdmin",
    "FrequenciaAdmin",
    "CidadeAdmin",
    "CorRacaAdmin",
    "CursoCertificadoAdmin",
    "EducadorAdmin",
    "EducadorEscolaAdmin",
    "EnderecoAdmin",
    "EnvioCadastroEducadorAdmin",
    "EixoPropostaAdmin",
    "EscolaAdmin",
    "EstadoAdmin",
    "FormacaoAdmin",
    "FuncaoEducadorAdmin",
    "InscricaoAdmin",
    "OpcaoDominioAdmin",
    "ProgramacaoSalaAdmin",
    "RefeicaoAdmin",
    "SalaAdmin",
    "TematicaSalaAdmin",
]

from .equipe_evento_admin import EquipeEventoAdmin, FuncaoEquipeAdmin
