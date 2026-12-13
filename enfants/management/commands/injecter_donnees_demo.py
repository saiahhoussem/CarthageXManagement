import unicodedata
from datetime import time, timedelta
from itertools import count
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from compte.models import Administrateur, Educateur, Parent, User
from enfants.models import (
    Activite,
    Allergie,
    ContactUrgence,
    DemandeInscription,
    Enfant,
    Groupe,
    InscriptionActivite,
    Paiement,
    PersonneAutorisee,
    Presence,
)

MOT_DE_PASSE_DEMO = "carthage123"
NOM_FICHIER_IDENTIFIANTS = "comptes_carthagekids.txt"
NOM_FICHIER_STRUCTURE = "structure_donnees_demo.txt"

COMPTEUR_TELEPHONE = count(1)


def enlever_accents(texte):
    normalise = unicodedata.normalize("NFKD", texte)
    return "".join(
        caractere
        for caractere in normalise
        if not unicodedata.combining(caractere)
    )


def generer_username(prenom, nom, usernames_existants):
    base = enlever_accents(f"{prenom[0]}{nom}").lower()
    base = "".join(
        caractere
        for caractere in base
        if caractere.isalnum()
    )

    username = base
    suffixe = 1

    while username in usernames_existants:
        suffixe += 1
        username = f"{base}{suffixe}"

    usernames_existants.add(username)
    return username


def generer_telephone():
    indice = next(COMPTEUR_TELEPHONE)
    return f"418-555-{1000 + indice:04d}"


def jour_passe(jours):
    return timezone.now().date() - timedelta(days=jours)


def jour_futur(jours):
    return timezone.now().date() + timedelta(days=jours)


class Command(BaseCommand):
    help = "Injecte un jeu de donnees de demonstration realiste dans la base."

    def handle(self, *args, **options):
        usernames_existants = set(
            User.objects.values_list("username", flat=True)
        )

        with transaction.atomic():
            administrateurs = self.creer_administrateurs(usernames_existants)
            educateurs = self.creer_educateurs(usernames_existants)
            groupes = self.creer_groupes(educateurs)
            familles = self.creer_parents(usernames_existants)
            enfants = self.creer_enfants(familles, groupes)
            self.creer_profils_enfants(enfants)
            activites = self.creer_activites(groupes)
            self.creer_inscriptions_et_paiements(activites, enfants)
            demandes = self.creer_demandes_inscription(familles)
            presences = self.creer_presences(enfants)

        chemin_identifiants = self.generer_fichier_identifiants(
            administrateurs,
            educateurs,
            familles,
        )

        chemin_structure = self.generer_fichier_structure_donnees(
            administrateurs=administrateurs,
            educateurs=educateurs,
            groupes=groupes,
            familles=familles,
            enfants=enfants,
            activites=activites,
            demandes=demandes,
            presences=presences,
        )

        self.stdout.write(
            self.style.SUCCESS(
                f"Donnees de demonstration injectees avec succes. "
                f"Identifiants ecrits dans {chemin_identifiants}. "
                f"Structure des donnees ecrite dans {chemin_structure}."
            )
        )

    def creer_ou_recuperer_compte(self, modele, role, prenom, nom, usernames_existants, est_superuser=False):
        existant = modele.objects.filter(
            first_name=prenom,
            last_name=nom,
        ).first()

        if existant:
            return existant

        username = generer_username(prenom, nom, usernames_existants)

        compte = modele(
            username=username,
            first_name=prenom,
            last_name=nom,
            email=f"{username}@carthagekids-demo.ca",
            telephone=generer_telephone(),
            role=role,
            is_superuser=est_superuser,
            is_staff=est_superuser,
        )
        compte.set_password(MOT_DE_PASSE_DEMO)
        compte.full_clean()
        compte.save()

        return compte

    def creer_administrateurs(self, usernames_existants):
        donnees = [
            ("Sami", "Ben Youssef", True),
            ("Nadia", "Chouikha", False),
        ]

        return [
            self.creer_ou_recuperer_compte(
                Administrateur,
                User.Role.ADMINISTRATEUR,
                prenom,
                nom,
                usernames_existants,
                est_superuser=superuser,
            )
            for prenom, nom, superuser in donnees
        ]

    def creer_educateurs(self, usernames_existants):
        donnees = [
            ("Karim", "Haddad"),
            ("Lea", "Fortin"),
            ("Yasmine", "Bouzid"),
            ("Mathieu", "Gagnon"),
            ("Amira", "Trabelsi"),
            ("Samir", "Ouertani"),
            ("Isabelle", "Tremblay"),
            ("Nabil", "Gharbi"),
        ]

        return [
            self.creer_ou_recuperer_compte(
                Educateur,
                User.Role.EDUCATEUR,
                prenom,
                nom,
                usernames_existants,
            )
            for prenom, nom in donnees
        ]

    def creer_groupes(self, educateurs):
        donnees = [
            ("Les Petits Poussins", Groupe.TrancheAge.BEBE, 8),
            ("Les Bebes Curieux", Groupe.TrancheAge.BEBE, 8),
            ("Les Explorateurs", Groupe.TrancheAge.TROTTEUR, 10),
            ("Les Petits Curieux", Groupe.TrancheAge.TROTTEUR, 10),
            ("Les Aventuriers", Groupe.TrancheAge.TROTTEUR, 10),
            ("Les Grands Reveurs", Groupe.TrancheAge.PRESCOLAIRE, 12),
            ("Les Etoiles Filantes", Groupe.TrancheAge.PRESCOLAIRE, 12),
            ("Les Jeunes Sages", Groupe.TrancheAge.PRESCOLAIRE, 12),
        ]

        groupes = []

        for (nom, tranche_age, capacite), educateur in zip(donnees, educateurs):
            groupe, _ = Groupe.objects.get_or_create(
                nom=nom,
                defaults={
                    "tranche_age": tranche_age,
                    "capacite": capacite,
                    "educateur": educateur,
                },
            )

            if groupe.educateur_id is None:
                groupe.educateur = educateur
                groupe.save(update_fields=["educateur"])

            groupes.append(groupe)

        return groupes

    def creer_parents(self, usernames_existants):
        donnees_familles = [
            [("Mehdi", "Khelifi"), ("Sarah", "Bergeron")],
            [("Antoine", "Lavoie"), ("Imen", "Saidi")],
            [("Oussama", "Jlassi"), ("Camille", "Dubois")],
            [("Olivier", "Pelletier"), ("Rania", "Mejri")],
            [("Houda", "Snoussi")],
            [("Catherine", "Roy")],
            [("Walid", "Abidi")],
            [("Genevieve", "Cote")],
            [("Khalil", "Mansour")],
            [("Marie-Eve", "Belanger")],
            [("Youssef", "Barhoumi")],
            [("Nizar", "Ayari"), ("Melissa", "Gagnon")],
            [("Hugo", "Bouchard"), ("Dorra", "Mabrouk")],
            [("Patrick", "Simard"), ("Sihem", "Jendoubi")],
            [("Francois", "Gauthier"), ("Ines", "Ben Salah")],
            [("Kevin", "Morin"), ("Nour", "Khemiri")],
            [("Sebastien", "Cloutier"), ("Amal", "Zouari")],
            [("Chedi", "Hammami")],
        ]

        familles = []

        for membres in donnees_familles:
            parents = [
                self.creer_ou_recuperer_compte(
                    Parent,
                    User.Role.PARENT,
                    prenom,
                    nom,
                    usernames_existants,
                )
                for prenom, nom in membres
            ]
            familles.append(parents)

        return familles

    def creer_enfants(self, familles, groupes):
        (
            groupe_poussins,
            groupe_bebes_curieux,
            groupe_explorateurs,
            groupe_curieux,
            groupe_aventuriers,
            groupe_reveurs,
            groupe_etoiles,
            groupe_sages,
        ) = groupes

        donnees_enfants = [
            (0, "Yanis", "Khelifi", 420, groupe_poussins),
            (0, "Nour", "Khelifi", 760, groupe_explorateurs),
            (1, "Leo", "Lavoie", 820, groupe_explorateurs),
            (1, "Maya", "Lavoie", 300, groupe_poussins),
            (2, "Mila", "Jlassi", 950, groupe_curieux),
            (2, "Adam", "Jlassi", 1050, groupe_curieux),
            (3, "Zoe", "Pelletier", 1450, groupe_reveurs),
            (3, "Noa", "Pelletier", 1000, groupe_aventuriers),
            (4, "Aymen", "Snoussi", 480, groupe_bebes_curieux),
            (4, "Yasmine", "Snoussi", 1200, groupe_aventuriers),
            (5, "Noah", "Roy", 700, groupe_explorateurs),
            (6, "Rayan", "Abidi", 980, groupe_curieux),
            (7, "Clara", "Cote", 1380, groupe_reveurs),
            (7, "Jade", "Cote", 1600, groupe_etoiles),
            (8, "Lina", "Mansour", 1700, groupe_etoiles),
            (9, "Emile", "Belanger", 360, groupe_bebes_curieux),
            (10, "Sofia", "Barhoumi", 1550, groupe_etoiles),
            (10, "Malak", "Barhoumi", 1400, groupe_reveurs),
            (11, "Omar", "Ayari", 500, groupe_poussins),
            (11, "Lilya", "Ayari", 1600, groupe_sages),
            (12, "Ryan", "Bouchard", 900, groupe_curieux),
            (12, "Sarra", "Bouchard", 1750, groupe_sages),
            (13, "Amine", "Simard", 250, groupe_bebes_curieux),
            (13, "Nadia", "Simard", 1100, groupe_aventuriers),
            (14, "Karim", "Gauthier", 1300, groupe_reveurs),
            (14, "Elyes", "Gauthier", 650, groupe_explorateurs),
            (15, "Youssef", "Morin", 1800, groupe_etoiles),
            (15, "Tasnim", "Morin", 400, groupe_poussins),
            (16, "Bilel", "Cloutier", 1650, groupe_sages),
            (16, "Chaima", "Cloutier", 850, groupe_aventuriers),
            (17, "Hamza", "Hammami", 1400, groupe_reveurs),
            (17, "Ranim", "Hammami", 580, groupe_bebes_curieux),
        ]

        enfants = []

        for indice_famille, prenom, nom, age_jours, groupe in donnees_enfants:
            enfant, cree = Enfant.objects.get_or_create(
                prenom=prenom,
                nom=nom,
                defaults={
                    "groupe": groupe,
                    "date_naissance": jour_passe(age_jours),
                },
            )

            if cree:
                enfant.full_clean()
                enfant.save()

            enfant.parents.set(familles[indice_famille])
            enfants.append(enfant)

        return enfants

    def creer_profils_enfants(self, enfants):
        donnees_allergies = {
            "Yanis": ("Arachides", "Eruption cutanee et gonflement du visage."),
            "Mila": ("Lait de vache", "Troubles digestifs et inconfort."),
            "Rayan": ("Oeufs", "Urticaire localisee."),
            "Jade": ("Fruits de mer", "Gonflement des levres."),
            "Emile": ("Pollen", "Eternuements et yeux larmoyants."),
            "Nadia": ("Arachides", "Demangeaisons et rougeurs."),
            "Hamza": ("Pollen", "Toux et congestion nasale."),
        }

        for enfant in enfants:
            if enfant.prenom in donnees_allergies and not enfant.allergie_set.exists():
                type_allergie, reaction = donnees_allergies[enfant.prenom]
                Allergie.objects.create(
                    enfant=enfant,
                    type_allergie=type_allergie,
                    reaction=reaction,
                )

            if not enfant.contacturgence_set.exists():
                ContactUrgence.objects.create(
                    enfant=enfant,
                    prenom="Grand-parent",
                    nom=enfant.nom,
                    telephone=generer_telephone(),
                )

            if not enfant.personneautorisee_set.exists():
                PersonneAutorisee.objects.create(
                    enfant=enfant,
                    prenom="Tante ou oncle",
                    nom=enfant.nom,
                    relation="Membre de la famille",
                    telephone=generer_telephone(),
                )

    def creer_activites(self, groupes):
        (
            groupe_poussins,
            groupe_bebes_curieux,
            groupe_explorateurs,
            groupe_curieux,
            groupe_aventuriers,
            groupe_reveurs,
            groupe_etoiles,
            groupe_sages,
        ) = groupes

        donnees = [
            {
                "nom": "Journee des couleurs",
                "date": jour_futur(10),
                "lieu": "Salle polyvalente",
                "frais_inscription": 0,
                "places_disponibles": 40,
                "heure_debut": time(9, 0),
                "heure_fin": time(11, 0),
                "description": "Une journee ludique autour des couleurs et de la creativite.",
                "groupes": [],
                "annulee": False,
            },
            {
                "nom": "Sortie a la cabane a sucre",
                "date": jour_futur(25),
                "lieu": "Erabliere Lavoie, Shawinigan",
                "frais_inscription": 15,
                "places_disponibles": 20,
                "heure_debut": time(9, 0),
                "heure_fin": time(15, 0),
                "description": "Une sortie printaniere pour decouvrir la cabane a sucre.",
                "groupes": [groupe_explorateurs, groupe_curieux],
                "annulee": False,
            },
            {
                "nom": "Atelier de peinture",
                "date": jour_futur(5),
                "lieu": "Local d'arts",
                "frais_inscription": 5,
                "places_disponibles": 30,
                "heure_debut": time(13, 0),
                "heure_fin": time(14, 30),
                "description": "Un atelier de peinture libre pour tous les groupes.",
                "groupes": [],
                "annulee": False,
            },
            {
                "nom": "Fete de fin d'annee",
                "date": jour_futur(40),
                "lieu": "Cour exterieure",
                "frais_inscription": 0,
                "places_disponibles": 60,
                "heure_debut": time(10, 0),
                "heure_fin": time(16, 0),
                "description": "La grande fete annuelle avec jeux et animations.",
                "groupes": [],
                "annulee": False,
            },
            {
                "nom": "Visite a la ferme educative",
                "date": jour_futur(18),
                "lieu": "Ferme Au Grand Air",
                "frais_inscription": 20,
                "places_disponibles": 18,
                "heure_debut": time(8, 30),
                "heure_fin": time(14, 0),
                "description": "Decouverte des animaux de la ferme pour les plus grands.",
                "groupes": [groupe_reveurs, groupe_etoiles],
                "annulee": False,
            },
            {
                "nom": "Spectacle de marionnettes",
                "date": jour_passe(15),
                "lieu": "Auditorium",
                "frais_inscription": 8,
                "places_disponibles": 50,
                "heure_debut": time(10, 0),
                "heure_fin": time(11, 0),
                "description": "Un spectacle de marionnettes pour petits et grands.",
                "groupes": [],
                "annulee": False,
            },
            {
                "nom": "Journee sportive",
                "date": jour_passe(7),
                "lieu": "Gymnase municipal",
                "frais_inscription": 10,
                "places_disponibles": 35,
                "heure_debut": time(9, 0),
                "heure_fin": time(12, 0),
                "description": "Des jeux sportifs adaptes a chaque groupe d'age.",
                "groupes": [],
                "annulee": False,
            },
            {
                "nom": "Camp de jour thematique",
                "date": jour_futur(60),
                "lieu": "Centre de plein air",
                "frais_inscription": 35,
                "places_disponibles": 15,
                "heure_debut": time(9, 0),
                "heure_fin": time(16, 0),
                "description": "Un camp de jour sur le theme de l'aventure.",
                "groupes": [groupe_poussins],
                "annulee": True,
            },
            {
                "nom": "Atelier de musique",
                "date": jour_futur(3),
                "lieu": "Local de musique",
                "frais_inscription": 0,
                "places_disponibles": 25,
                "heure_debut": time(10, 0),
                "heure_fin": time(11, 0),
                "description": "Decouverte des instruments et chansons en groupe.",
                "groupes": [],
                "annulee": False,
            },
            {
                "nom": "Journee pyjama",
                "date": jour_passe(20),
                "lieu": "Salle polyvalente",
                "frais_inscription": 0,
                "places_disponibles": 45,
                "heure_debut": time(9, 0),
                "heure_fin": time(12, 0),
                "description": "Une journee detente en pyjama avec histoires et collations.",
                "groupes": [],
                "annulee": False,
            },
            {
                "nom": "Chasse aux tresors",
                "date": jour_futur(14),
                "lieu": "Parc du Boise",
                "frais_inscription": 7,
                "places_disponibles": 22,
                "heure_debut": time(13, 30),
                "heure_fin": time(15, 0),
                "description": "Une chasse aux tresors en plein air pour les plus actifs.",
                "groupes": [groupe_aventuriers, groupe_reveurs],
                "annulee": False,
            },
            {
                "nom": "Visite au zoo",
                "date": jour_futur(35),
                "lieu": "Zoo de Quebec",
                "frais_inscription": 25,
                "places_disponibles": 24,
                "heure_debut": time(8, 0),
                "heure_fin": time(15, 30),
                "description": "Une sortie d'une journee complete pour observer les animaux.",
                "groupes": [groupe_etoiles, groupe_sages],
                "annulee": False,
            },
            {
                "nom": "Atelier de cuisine",
                "date": jour_passe(10),
                "lieu": "Cuisine communautaire",
                "frais_inscription": 6,
                "places_disponibles": 20,
                "heure_debut": time(10, 0),
                "heure_fin": time(11, 30),
                "description": "Preparation de collations saines en petits groupes.",
                "groupes": [],
                "annulee": False,
            },
            {
                "nom": "Journee des metiers",
                "date": jour_futur(50),
                "lieu": "Salle polyvalente",
                "frais_inscription": 0,
                "places_disponibles": 40,
                "heure_debut": time(9, 30),
                "heure_fin": time(11, 30),
                "description": "Des parents viennent presenter leur metier aux enfants.",
                "groupes": [],
                "annulee": False,
            },
            {
                "nom": "Spectacle de magie",
                "date": jour_passe(30),
                "lieu": "Auditorium",
                "frais_inscription": 10,
                "places_disponibles": 50,
                "heure_debut": time(10, 30),
                "heure_fin": time(11, 30),
                "description": "Un magicien presente un spectacle adapte aux tout-petits.",
                "groupes": [],
                "annulee": False,
            },
            {
                "nom": "Sortie piscine",
                "date": jour_futur(21),
                "lieu": "Centre aquatique municipal",
                "frais_inscription": 12,
                "places_disponibles": 18,
                "heure_debut": time(13, 0),
                "heure_fin": time(15, 0),
                "description": "Une sortie a la piscine encadree par les educateurs.",
                "groupes": [groupe_explorateurs, groupe_curieux, groupe_aventuriers],
                "annulee": False,
            },
            {
                "nom": "Atelier de bricolage",
                "date": jour_futur(7),
                "lieu": "Local d'arts",
                "frais_inscription": 4,
                "places_disponibles": 16,
                "heure_debut": time(9, 30),
                "heure_fin": time(10, 30),
                "description": "Creation de bricolages adaptes aux tout-petits.",
                "groupes": [groupe_poussins, groupe_bebes_curieux],
                "annulee": False,
            },
            {
                "nom": "Fete d'halloween",
                "date": jour_passe(45),
                "lieu": "Cour exterieure",
                "frais_inscription": 0,
                "places_disponibles": 55,
                "heure_debut": time(13, 0),
                "heure_fin": time(15, 0),
                "description": "Deguisements, jeux et collations pour l'halloween.",
                "groupes": [],
                "annulee": False,
            },
            {
                "nom": "Journee cinema",
                "date": jour_futur(28),
                "lieu": "Salle polyvalente",
                "frais_inscription": 8,
                "places_disponibles": 45,
                "heure_debut": time(13, 0),
                "heure_fin": time(14, 30),
                "description": "Visionnement d'un film familial avec mais souffle.",
                "groupes": [],
                "annulee": False,
            },
            {
                "nom": "Atelier de jardinage",
                "date": jour_passe(5),
                "lieu": "Jardin de la garderie",
                "frais_inscription": 0,
                "places_disponibles": 20,
                "heure_debut": time(10, 0),
                "heure_fin": time(11, 0),
                "description": "Plantation de fleurs et de legumes avec les educateurs.",
                "groupes": [groupe_reveurs, groupe_etoiles, groupe_sages],
                "annulee": False,
            },
            {
                "nom": "Course aux oeufs",
                "date": jour_futur(70),
                "lieu": "Cour exterieure",
                "frais_inscription": 0,
                "places_disponibles": 50,
                "heure_debut": time(10, 0),
                "heure_fin": time(11, 30),
                "description": "Une course aux oeufs festive pour tous les groupes.",
                "groupes": [],
                "annulee": False,
            },
            {
                "nom": "Visite a la bibliotheque",
                "date": jour_passe(12),
                "lieu": "Bibliotheque municipale",
                "frais_inscription": 0,
                "places_disponibles": 30,
                "heure_debut": time(9, 30),
                "heure_fin": time(10, 30),
                "description": "Heure du conte et decouverte des livres jeunesse.",
                "groupes": [],
                "annulee": False,
            },
            {
                "nom": "Journee des sciences",
                "date": jour_futur(42),
                "lieu": "Salle polyvalente",
                "frais_inscription": 9,
                "places_disponibles": 28,
                "heure_debut": time(9, 0),
                "heure_fin": time(10, 30),
                "description": "Des experiences scientifiques simples et amusantes.",
                "groupes": [groupe_etoiles, groupe_sages],
                "annulee": False,
            },
        ]

        activites = []

        for info in donnees:
            activite, cree = Activite.objects.get_or_create(
                nom=info["nom"],
                defaults={
                    "date": info["date"],
                    "lieu": info["lieu"],
                    "frais_inscription": info["frais_inscription"],
                    "places_disponibles": info["places_disponibles"],
                    "heure_debut": info["heure_debut"],
                    "heure_fin": info["heure_fin"],
                    "description": info["description"],
                    "annulee": info["annulee"],
                },
            )

            if cree and info["groupes"]:
                activite.groupes.set(info["groupes"])

            activites.append(activite)

        return activites

    def creer_inscriptions_et_paiements(self, activites, enfants):
        enfants_par_groupe = {}

        for enfant in enfants:
            enfants_par_groupe.setdefault(enfant.groupe_id, []).append(enfant)

        for activite in activites:
            if activite.annulee:
                continue

            groupes_cibles = list(activite.groupes.all())

            if groupes_cibles:
                enfants_eligibles = [
                    enfant
                    for groupe in groupes_cibles
                    for enfant in enfants_par_groupe.get(groupe.pk, [])
                ]
            else:
                enfants_eligibles = enfants

            nombre_a_inscrire = max(len(enfants_eligibles) * 2 // 3, 1)

            for enfant in enfants_eligibles[:nombre_a_inscrire]:
                inscription, cree_inscription = InscriptionActivite.objects.get_or_create(
                    activite=activite,
                    enfant=enfant,
                )

                if activite.frais_inscription > 0 and enfant != enfants_eligibles[0]:
                    parent = enfant.parents.first()

                    if parent is not None:
                        Paiement.objects.get_or_create(
                            inscription=inscription,
                            defaults={
                                "parent": parent,
                                "montant": activite.frais_inscription,
                            },
                        )

    def creer_demandes_inscription(self, familles):
        donnees = [
            (5, "Felix", "Roy", 900, ""),
            (10, "Ines", "Barhoumi", 1500, "Disponible immediatement."),
            (17, "Sami", "Hammami", 300, ""),
            (13, "Leila", "Simard", 1800, "Deuxieme enfant de la famille."),
            (8, "Amir", "Mansour", 600, "Cherche une place pour le printemps."),
            (1, "Sophie", "Lavoie", 2000, ""),
        ]

        demandes = []

        for indice_famille, prenom_enfant, nom_enfant, age_jours, note in donnees:
            parent = familles[indice_famille][0]

            demande, _ = DemandeInscription.objects.get_or_create(
                parent=parent,
                prenom_enfant=prenom_enfant,
                nom_enfant=nom_enfant,
                defaults={
                    "date_naissance": jour_passe(age_jours),
                    "note": note,
                },
            )
            demandes.append(demande)

        return demandes

    def creer_presences(self, enfants):
        enfants_par_nom = {
            (enfant.prenom, enfant.nom): enfant
            for enfant in enfants
        }

        donnees = [
            ("Yanis", "Khelifi", Presence.Type.ABSENCE, 5, time(8, 30), None,
             "Enfant malade, fievre.", Presence.SourceSignalement.PARENT),
            ("Leo", "Lavoie", Presence.Type.RETARD, 3, time(9, 15), time(9, 45),
             "Retard du matin, circulation.", Presence.SourceSignalement.PARENT),
            ("Mila", "Jlassi", Presence.Type.ABSENCE, 10, time(8, 0), None,
             "Rendez-vous medical.", Presence.SourceSignalement.EDUCATEUR),
            ("Rayan", "Abidi", Presence.Type.RETARD, 2, time(8, 45), time(9, 10),
             "Reveil tardif.", Presence.SourceSignalement.EDUCATEUR),
            ("Clara", "Cote", Presence.Type.ABSENCE, 20, time(8, 0), None,
             "Voyage familial.", Presence.SourceSignalement.PARENT),
            ("Lina", "Mansour", Presence.Type.RETARD, 6, time(9, 0), time(9, 20),
             "Transport en retard.", Presence.SourceSignalement.PARENT),
            ("Emile", "Belanger", Presence.Type.ABSENCE, 14, time(8, 15), None,
             "Conge familial.", Presence.SourceSignalement.EDUCATEUR),
            ("Sofia", "Barhoumi", Presence.Type.RETARD, 1, time(8, 50), time(9, 5),
             "Rendez-vous chez le dentiste.", Presence.SourceSignalement.PARENT),
            ("Omar", "Ayari", Presence.Type.ABSENCE, 8, time(8, 0), None,
             "Grippe saisonniere.", Presence.SourceSignalement.EDUCATEUR),
            ("Karim", "Gauthier", Presence.Type.RETARD, 4, time(9, 5), time(9, 30),
             "Retard mineur.", Presence.SourceSignalement.EDUCATEUR),
        ]

        presences = []

        for prenom, nom, type_presence, jours_passes, heure, heure_fin, motif, source in donnees:
            enfant = enfants_par_nom.get((prenom, nom))

            if enfant is None:
                continue

            defauts = {
                "heure": heure,
                "heure_fin": heure_fin,
                "motif": motif,
                "source_signalement": source,
            }

            if source == Presence.SourceSignalement.PARENT:
                defauts["parent"] = enfant.parents.first()
            elif source == Presence.SourceSignalement.EDUCATEUR:
                defauts["educateur"] = enfant.groupe.educateur

            presence, _ = Presence.objects.get_or_create(
                enfant=enfant,
                date=jour_passe(jours_passes),
                type=type_presence,
                defaults=defauts,
            )
            presences.append(presence)

        return presences

    def generer_fichier_identifiants(self, administrateurs, educateurs, familles):
        chemin = Path(settings.BASE_DIR) / NOM_FICHIER_IDENTIFIANTS

        lignes = [
            "CarthageKids - Comptes de demonstration",
            "=" * 50,
            "",
            f"Mot de passe pour tous les comptes ci-dessous : {MOT_DE_PASSE_DEMO}",
            "",
            "Administrateurs",
            "-" * 50,
        ]

        for administrateur in administrateurs:
            etiquette = " (superutilisateur)" if administrateur.is_superuser else ""
            lignes.append(
                f"{administrateur.first_name} {administrateur.last_name} - "
                f"{administrateur.username}{etiquette}"
            )

        lignes += [
            "",
            "Educateurs(trices)",
            "-" * 50,
        ]

        for educateur in educateurs:
            lignes.append(f"{educateur.first_name} {educateur.last_name} - {educateur.username}")

        lignes += [
            "",
            "Parents",
            "-" * 50,
        ]

        for parents in familles:
            for parent in parents:
                lignes.append(f"{parent.first_name} {parent.last_name} - {parent.username}")

        lignes.append("")

        chemin.write_text("\n".join(lignes), encoding="utf-8")

        return chemin

    def generer_fichier_structure_donnees(
        self,
        administrateurs,
        educateurs,
        groupes,
        familles,
        enfants,
        activites,
        demandes,
        presences,
    ):
        chemin = Path(settings.BASE_DIR) / NOM_FICHIER_STRUCTURE

        nb_parents = sum(len(parents) for parents in familles)
        nb_inscriptions = InscriptionActivite.objects.filter(
            enfant__in=enfants
        ).count()
        nb_paiements = Paiement.objects.filter(
            inscription__enfant__in=enfants
        ).count()

        lignes = [
            "CarthageKids - Structure des donnees de demonstration",
            "=" * 60,
            "",
            "Volumes injectes",
            "-" * 60,
            f"Administrateurs : {len(administrateurs)}",
            f"Educateurs(trices) : {len(educateurs)}",
            f"Groupes : {len(groupes)}",
            f"Familles : {len(familles)}",
            f"Parents : {nb_parents}",
            f"Enfants : {len(enfants)}",
            f"Activites : {len(activites)}",
            f"Inscriptions a des activites : {nb_inscriptions}",
            f"Paiements : {nb_paiements}",
            f"Demandes d'inscription en attente : {len(demandes)}",
            f"Signalements de presence (absences/retards) : {len(presences)}",
            "",
            f"Mot de passe partage par tous les comptes : {MOT_DE_PASSE_DEMO}",
            "",
            "Relations entre les entites",
            "-" * 60,
            "Administrateur, Educateur(trice) et Parent heritent tous du meme",
            "modele User (compte.User), qui porte le role, le telephone et les",
            "identifiants de connexion. Un compte appartient a un seul de ces",
            "trois types a la fois.",
            "",
            "Chaque Groupe est associe a au plus un Educateur(trice) (relation",
            "un-a-un) : un educateur gere un seul groupe, et un groupe doit",
            "avoir un educateur assigne avant de pouvoir accueillir des enfants.",
            "",
            "Chaque Enfant appartient a un seul Groupe (plusieurs enfants par",
            "groupe) et peut etre lie a un ou plusieurs Parents (relation",
            "plusieurs-a-plusieurs), et inversement un Parent peut avoir",
            "plusieurs enfants.",
            "",
            "Allergie, ContactUrgence et PersonneAutorisee sont chacun lies a",
            "un seul Enfant (plusieurs enregistrements possibles par enfant).",
            "",
            "Une Activite peut cibler un ou plusieurs Groupes (relation",
            "plusieurs-a-plusieurs) ; si aucun groupe n'est selectionne,",
            "l'activite s'adresse a tous les groupes.",
            "",
            "Un enfant s'inscrit a une activite via une InscriptionActivite",
            "(un lien unique par couple activite/enfant). Si l'activite est",
            "payante, l'inscription peut avoir un Paiement associe (relation",
            "un-a-un), lequel est rattache a un Parent qui a effectue le",
            "paiement.",
            "",
            "Une DemandeInscription est faite par un Parent pour un enfant qui",
            "n'est pas encore inscrit a la garderie ; elle reste En attente,",
            "Approuvee ou Refusee, et son approbation mene normalement a la",
            "creation d'un Enfant.",
            "",
            "Une Presence (absence ou retard) est liee a un seul Enfant, et",
            "signalee soit par un Parent, soit par un Educateur(trice), soit",
            "par un Administrateur, selon le champ source_signalement.",
            "",
        ]

        chemin.write_text("\n".join(lignes), encoding="utf-8")

        return chemin
