from django.core.management.base import BaseCommand, CommandError

from desk.predictions import matured_rows
from learning.train import save, train_model


class Command(BaseCommand):
    help = (
        "Fit a separate local model from eligible original plans. No rows are uploaded."
    )

    def handle(self, **options):
        rows = list(matured_rows())
        try:
            data = train_model(rows, "local")
        except ImportError as exc:
            raise CommandError(
                "Install requirements-ml.txt in the active environment first."
            ) from exc
        except ValueError as exc:
            raise CommandError(f"Found {len(rows)} eligible plans. {exc}") from exc
        save(data)
        self.stdout.write(
            "Saved learning/local.json. Review the metrics before selecting DAYMARK_MODEL=local."
        )
