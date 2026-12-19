"""QgsProcessingProvider registering 5 STAC-direct CoRE Stack Processing algorithms."""

from __future__ import annotations

import os

from qgis.core import QgsProcessingProvider
from qgis.PyQt.QtGui import QIcon

from .algorithms import (
    BatchStacDossierAlgorithm,
    EnrichLocationCodesAlgorithm,
    FetchStacLayersAlgorithm,
    MergeDedupMwsAlgorithm,
    ShrugSocioEnvSynthesisAlgorithm,
)


class CoreStackProcessingProvider(QgsProcessingProvider):
    def id(self) -> str:
        return "corestack"

    def name(self) -> str:
        return "CoRE Stack STAC & Methodologies"

    def longName(self) -> str:
        return "CoRE Stack Public STAC Layers, NRM Methodologies & Spatial Indexing"

    def icon(self) -> QIcon:
        icon_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "icons", "icon.png")
        return QIcon(icon_path)

    def loadAlgorithms(self):
        self.addAlgorithm(FetchStacLayersAlgorithm())
        self.addAlgorithm(MergeDedupMwsAlgorithm())
        self.addAlgorithm(BatchStacDossierAlgorithm())
        self.addAlgorithm(ShrugSocioEnvSynthesisAlgorithm())
        self.addAlgorithm(EnrichLocationCodesAlgorithm())
