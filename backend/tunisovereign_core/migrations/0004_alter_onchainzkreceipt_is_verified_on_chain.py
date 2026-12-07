"""Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""

from django.db import migrations, models


def mark_mock_receipts_unverified(apps, schema_editor):
    Receipt = apps.get_model("tunisovereign_core", "OnChainZKReceipt")
    Receipt.objects.filter(network_name="MOCK").update(is_verified_on_chain=False)


class Migration(migrations.Migration):

    dependencies = [
        ("tunisovereign_core", "0003_onchainzkreceipt_private_witness_json_and_more"),
    ]

    operations = [
        migrations.AlterField(
            model_name="onchainzkreceipt",
            name="is_verified_on_chain",
            field=models.BooleanField(default=False),
        ),
        migrations.RunPython(
            mark_mock_receipts_unverified,
            migrations.RunPython.noop,
        ),
    ]
