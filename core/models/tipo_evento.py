from .opcao_dominio import OpcaoDominio


class TipoEvento(OpcaoDominio):
    """Tipos de evento disponíveis para as atividades."""

    class Meta(OpcaoDominio.Meta):
        db_table = "core_tipo_evento"
        verbose_name = "tipo de evento"
        verbose_name_plural = "tipos de evento"
