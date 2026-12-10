"""Planning job registration for the shared Celery worker."""
from app.engines.dependency_graph.relationships import run_import
from app.engines.optimisation.service import run_optimise
from app.engines.rationalisation.service import run_candidates
from app.engines.reporting.service import run_export
from app.engines.reporting.service import run_generate as run_report
from app.engines.treatment.service import run_generate as run_treatment
from app.jobs.celery_app import register

register("graph.import")(run_import)
register("treatment.generate")(run_treatment)
register("rationalisation.generate")(run_candidates)
register("roadmap.optimise")(run_optimise)
register("report.generate")(run_report)
register("report.export")(run_export)

