"""QgsProcessingProvider registering 10 CoRE Stack socio-ecological & watershed Processing algorithms."""

from __future__ import annotations

import os

from qgis.core import QgsProcessingProvider
from qgis.PyQt.QtGui import QIcon

from .algorithms import (
    AoiLandscapeBreakdownAlgorithm,
    BatchStacDossierAlgorithm,
    EnrichLocationCodesAlgorithm,
    FetchStacLayersAlgorithm,
    MergeDedupMwsAlgorithm,
    NrmSiteSuitabilityAlgorithm,
    ShrugSocioEnvSynthesisAlgorithm,
    SimulateWaterFlowAlgorithm,
    TraceWatershedNetworkAlgorithm,
    WatershedStressDiagnosticAlgorithm,
)


class CoreStackProcessingProvider(QgsProcessingProvider):
    def id(self) -> str:
        return "corestack"

    def name(self) -> str:
        return "CoRE Stack"

    def longName(self) -> str:
        return "CoRE Stack Socio-Ecological & Watershed Methodologies"

    def icon(self) -> QIcon:
        icon_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "icons", "icon.png")
        return QIcon(icon_path)

    def loadAlgorithms(self):
        self.addAlgorithm(FetchStacLayersAlgorithm())
        self.addAlgorithm(WatershedStressDiagnosticAlgorithm())
        self.addAlgorithm(TraceWatershedNetworkAlgorithm())
        self.addAlgorithm(AoiLandscapeBreakdownAlgorithm())
        self.addAlgorithm(NrmSiteSuitabilityAlgorithm())
        self.addAlgorithm(MergeDedupMwsAlgorithm())
        self.addAlgorithm(BatchStacDossierAlgorithm())
        self.addAlgorithm(ShrugSocioEnvSynthesisAlgorithm())
        self.addAlgorithm(EnrichLocationCodesAlgorithm())
        self.addAlgorithm(SimulateWaterFlowAlgorithm())
