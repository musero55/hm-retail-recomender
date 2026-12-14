"""
Encender, apagar y consultar el estado de la base de datos RDS (hm-retail-db).

El RDS cobra por cada hora encendido, haga consultas o no: se enciende al empezar
a trabajar y se apaga al terminar.

Uso (desde la raíz del proyecto, con el entorno .venv):
    python -m src.aws.rds_power status
    python -m src.aws.rds_power start     # espera a que esté disponible (~3-5 min)
    python -m src.aws.rds_power stop

Credenciales: usa AWS_RDS_ACCESS_KEY_ID / AWS_RDS_SECRET_ACCESS_KEY del .env (un usuario
IAM que solo puede encender, apagar y consultar esta base de datos). Si no están, boto3
busca las credenciales por defecto (~/.aws/credentials, SSO o rol de IAM).

Aviso de AWS: una base de datos parada se vuelve a encender sola a los 7 días.

Política mínima del usuario IAM (sustituir <ACCOUNT_ID>):
    {
      "Version": "2012-10-17",
      "Statement": [{
        "Effect": "Allow",
        "Action": ["rds:DescribeDBInstances", "rds:StartDBInstance", "rds:StopDBInstance"],
        "Resource": "arn:aws:rds:eu-north-1:<ACCOUNT_ID>:db:hm-retail-db"
      }]
    }
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import boto3
from botocore.exceptions import ClientError
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")

DB_INSTANCE_ID = os.getenv("DB_INSTANCE_ID", "hm-retail-db")
REGION = os.getenv("AWS_REGION", "eu-north-1")


def _client():
    key, secret = os.getenv("AWS_RDS_ACCESS_KEY_ID"), os.getenv("AWS_RDS_SECRET_ACCESS_KEY")
    if key and secret:
        session = boto3.Session(aws_access_key_id=key, aws_secret_access_key=secret, region_name=REGION)
    else:
        session = boto3.Session(region_name=REGION)
    return session.client("rds")


def status(rds) -> str:
    db = rds.describe_db_instances(DBInstanceIdentifier=DB_INSTANCE_ID)["DBInstances"][0]
    return db["DBInstanceStatus"]   # available · stopped · starting · stopping · ...


def start(rds) -> None:
    st = status(rds)
    if st == "available":
        print(f"{DB_INSTANCE_ID} ya está encendida.")
        return
    if st != "stopped":
        print(f"{DB_INSTANCE_ID} está en estado '{st}': espera a que termine y vuelve a intentarlo.")
        return
    rds.start_db_instance(DBInstanceIdentifier=DB_INSTANCE_ID)
    print(f"Encendiendo {DB_INSTANCE_ID}… (suele tardar 3-5 minutos)")
    rds.get_waiter("db_instance_available").wait(
        DBInstanceIdentifier=DB_INSTANCE_ID, WaiterConfig={"Delay": 20, "MaxAttempts": 45}
    )
    print("Lista: ya puedes conectarte desde los notebooks.")


def stop(rds) -> None:
    st = status(rds)
    if st == "stopped":
        print(f"{DB_INSTANCE_ID} ya está apagada.")
        return
    if st != "available":
        print(f"{DB_INSTANCE_ID} está en estado '{st}': espera a que termine y vuelve a intentarlo.")
        return
    rds.stop_db_instance(DBInstanceIdentifier=DB_INSTANCE_ID)
    print(f"Apagando {DB_INSTANCE_ID}. Deja de cobrar la instancia; el disco se sigue cobrando.")
    print("Recuerda: AWS la vuelve a encender sola a los 7 días.")


def main() -> None:
    accion = sys.argv[1] if len(sys.argv) > 1 else "status"
    rds = _client()
    try:
        if accion == "start":
            start(rds)
        elif accion == "stop":
            stop(rds)
        elif accion == "status":
            print(f"{DB_INSTANCE_ID}: {status(rds)}")
        else:
            print("Uso: python -m src.aws.rds_power [status|start|stop]")
            sys.exit(2)
    except ClientError as e:
        codigo = e.response["Error"]["Code"]
        if codigo in ("AccessDenied", "AccessDeniedException", "UnauthorizedOperation"):
            print("Sin permiso: el usuario IAM necesita rds:DescribeDBInstances, rds:StartDBInstance "
                  "y rds:StopDBInstance sobre esta base de datos (política al principio de este fichero).")
        raise


if __name__ == "__main__":
    main()
