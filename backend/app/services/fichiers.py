"""Stockage des fichiers des cabinets (pièces jointes RH, fichiers d'import).

En production, les fichiers vont dans un stockage objet compatible S3
externe (**RustFS mutualisé géré par la Console**), dans le bucket configuré
par `S3_BUCKET`. Chaque fichier est rangé sous le préfixe de son cabinet :

    cabinets/<id du cabinet>/salaries/<id du salarié>/<nom>   pièces jointes RH
    cabinets/<id du cabinet>/imports/<uuid>_<nom>             fichiers d'import

Le bucket est privé : seule l'API possède les clés d'accès, et elle applique
ses contrôles de portée avant de lire un fichier. Le préfixe par cabinet sert
à l'exploitation (volume par cabinet, export ou purge d'un cabinet), pas à la
sécurité.

Sans `S3_ENDPOINT` (développement, tests), les fichiers sont écrits sur disque
dans `STOCKAGE_DOSSIER_LOCAL`, avec les mêmes clés.
"""
from __future__ import annotations

import logging
import threading
from pathlib import Path, PurePosixPath
from typing import Optional, Protocol

from app.config import settings

logger = logging.getLogger(__name__)


class FichierIntrouvable(LookupError):
    """Aucun fichier sous cette clé."""


class StockageFichiersIndisponible(RuntimeError):
    """Le stockage objet ne répond pas ou refuse l'opération."""


def cle_cabinet(cabinet_id: int, *parties: str) -> str:
    """Clé d'un fichier sous le préfixe de son cabinet."""
    for p in parties:
        if not p or "/" in p or p in (".", ".."):
            raise ValueError(f"Segment de clé invalide : {p!r}")
    return "/".join(("cabinets", str(int(cabinet_id)), *parties))


def _verifier_cle(cle: str) -> str:
    chemin = PurePosixPath(cle)
    if not cle or chemin.is_absolute() or ".." in chemin.parts:
        raise ValueError(f"Clé de fichier invalide : {cle!r}")
    return cle


class Stockage(Protocol):
    def deposer(self, cle: str, contenu: bytes, type_contenu: str = "application/octet-stream") -> None: ...
    def lire(self, cle: str) -> bytes: ...
    def supprimer(self, cle: str) -> None: ...
    def existe(self, cle: str) -> bool: ...


class StockageLocal:
    """Fichiers sur disque (développement, tests)."""

    def __init__(self, racine: str | Path):
        self.racine = Path(racine)

    def _chemin(self, cle: str) -> Path:
        return self.racine / _verifier_cle(cle)

    def deposer(self, cle: str, contenu: bytes, type_contenu: str = "application/octet-stream") -> None:
        chemin = self._chemin(cle)
        try:
            chemin.parent.mkdir(parents=True, exist_ok=True)
            chemin.write_bytes(contenu)
        except OSError as exc:
            raise StockageFichiersIndisponible(f"Écriture impossible dans {self.racine} : {exc}") from exc

    def lire(self, cle: str) -> bytes:
        chemin = self._chemin(cle)
        if not chemin.is_file():
            raise FichierIntrouvable(cle)
        return chemin.read_bytes()

    def supprimer(self, cle: str) -> None:
        self._chemin(cle).unlink(missing_ok=True)

    def existe(self, cle: str) -> bool:
        return self._chemin(cle).is_file()


class StockageS3:
    """Bucket S3 externe. Le bucket est créé au premier usage s'il manque."""

    def __init__(self, endpoint: str, access_key: str, secret_key: str, bucket: str, region: str):
        import boto3
        from botocore.config import Config

        self.bucket = bucket
        self.client = boto3.client(
            "s3",
            endpoint_url=endpoint,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            region_name=region,
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "path"},
                connect_timeout=3,
                read_timeout=30,
                retries={"max_attempts": 3, "mode": "standard"},
            ),
        )
        self._bucket_pret = False
        self._verrou = threading.Lock()

    def _erreur(self, operation: str, exc: Exception) -> StockageFichiersIndisponible:
        logger.error("Stockage objet : échec de %s : %s", operation, exc)
        return StockageFichiersIndisponible(f"Stockage des documents indisponible ({operation}).")

    def _preparer_bucket(self) -> None:
        if self._bucket_pret:
            return
        from botocore.exceptions import BotoCoreError, ClientError

        with self._verrou:
            if self._bucket_pret:
                return
            try:
                self.client.head_bucket(Bucket=self.bucket)
            except ClientError as exc:
                if exc.response.get("Error", {}).get("Code") not in ("404", "NoSuchBucket", "NotFound"):
                    raise self._erreur("vérification du bucket", exc) from exc
                try:
                    self.client.create_bucket(Bucket=self.bucket)
                    logger.info("Bucket %s créé.", self.bucket)
                except ClientError as exc2:
                    if exc2.response.get("Error", {}).get("Code") not in ("BucketAlreadyOwnedByYou", "BucketAlreadyExists"):
                        raise self._erreur("création du bucket", exc2) from exc2
            except BotoCoreError as exc:
                raise self._erreur("connexion", exc) from exc
            self._bucket_pret = True

    def deposer(self, cle: str, contenu: bytes, type_contenu: str = "application/octet-stream") -> None:
        from botocore.exceptions import BotoCoreError, ClientError

        self._preparer_bucket()
        try:
            self.client.put_object(Bucket=self.bucket, Key=_verifier_cle(cle), Body=contenu, ContentType=type_contenu)
        except (BotoCoreError, ClientError) as exc:
            raise self._erreur("dépôt", exc) from exc

    def lire(self, cle: str) -> bytes:
        from botocore.exceptions import BotoCoreError, ClientError

        self._preparer_bucket()
        try:
            return self.client.get_object(Bucket=self.bucket, Key=_verifier_cle(cle))["Body"].read()
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in ("NoSuchKey", "404", "NotFound"):
                raise FichierIntrouvable(cle) from exc
            raise self._erreur("lecture", exc) from exc
        except BotoCoreError as exc:
            raise self._erreur("lecture", exc) from exc

    def supprimer(self, cle: str) -> None:
        from botocore.exceptions import BotoCoreError, ClientError

        self._preparer_bucket()
        try:
            self.client.delete_object(Bucket=self.bucket, Key=_verifier_cle(cle))
        except (BotoCoreError, ClientError) as exc:
            raise self._erreur("suppression", exc) from exc

    def existe(self, cle: str) -> bool:
        from botocore.exceptions import BotoCoreError, ClientError

        self._preparer_bucket()
        try:
            self.client.head_object(Bucket=self.bucket, Key=_verifier_cle(cle))
            return True
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in ("NoSuchKey", "404", "NotFound"):
                return False
            raise self._erreur("lecture", exc) from exc
        except BotoCoreError as exc:
            raise self._erreur("lecture", exc) from exc


_verrou = threading.Lock()
_stockage: Optional[Stockage] = None


def stockage() -> Stockage:
    """Stockage configuré (S3 si `S3_ENDPOINT`, sinon disque local)."""
    global _stockage
    if _stockage is None:
        with _verrou:
            if _stockage is None:
                if settings.S3_ENDPOINT:
                    if not (settings.S3_ACCESS_KEY and settings.S3_SECRET_KEY):
                        raise RuntimeError("S3_ENDPOINT défini sans S3_ACCESS_KEY / S3_SECRET_KEY.")
                    _stockage = StockageS3(
                        settings.S3_ENDPOINT, settings.S3_ACCESS_KEY, settings.S3_SECRET_KEY,
                        settings.S3_BUCKET, settings.S3_REGION,
                    )
                else:
                    _stockage = StockageLocal(settings.STOCKAGE_DOSSIER_LOCAL)
    return _stockage


def reinitialiser() -> None:
    """Oublie le stockage configuré (tests)."""
    global _stockage
    with _verrou:
        _stockage = None
