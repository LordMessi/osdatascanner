# Generated for T42: keep the signed file of installed scanning packs, and hold uploaded pack
# files between their test and their import.

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("os2datascanner", "0198_scanpack_built_in"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="scanpack",
            name="file",
            field=models.BinaryField(blank=True, editable=False, null=True,
                                     verbose_name="pack file"),
        ),
        migrations.CreateModel(
            name="PendingPack",
            fields=[
                ("id", models.AutoField(auto_created=True, primary_key=True, serialize=False,
                                        verbose_name="ID")),
                ("kind", models.CharField(choices=[("scan", "scan"), ("language", "language")],
                                          max_length=10)),
                ("file_name", models.CharField(blank=True, max_length=200)),
                ("data", models.BinaryField()),
                ("sha256", models.CharField(max_length=64)),
                ("report", models.JSONField(default=dict)),
                ("uploaded_at", models.DateTimeField(auto_now_add=True)),
                ("uploaded_by", models.ForeignKey(
                    null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+",
                    to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ("-uploaded_at",)},
        ),
    ]
