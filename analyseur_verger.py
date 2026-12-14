import logging
import pandas as pd
import pdfplumber
from typing import Dict, Any

# Setup logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger('AnalyseurVerger')

class AnalyseurVerger:
    """
    Classe d'analyse de précision pour un verger de pommiers.
    Croise les données microclimatiques sous frondaison (GSP-6)
    avec les données macro-météorologiques (agent Doula).
    """
    def __init__(self, nom_verger: str = "Verger Principal"):
        self.nom_verger = nom_verger

    def analyser_risques(self, donnees_gsp6: Dict[str, Any], donnees_doula: Dict[str, Any]) -> Dict[str, bool]:
        temp_sous_arbre = float(donnees_gsp6.get('temperature', 0.0))
        hum_sous_arbre = float(donnees_gsp6.get('humidite', 0.0))
        vent_global = float(donnees_doula.get('vitesse_vent', 0.0))
        et0_global = float(donnees_doula.get('et0', 0.0))
        meteo_globale = str(donnees_doula.get('condition_meteo', '')).lower()

        alertes = {
            'risque_tavelure': False,
            'alerte_irrigation': False,
            'alerte_coup_de_soleil': False
        }

        # Risque tavelure: Température entre 10 et 25°C et humidité > 90%
        condition_favorable_tavelure = (10.0 <= temp_sous_arbre <= 25.0) and (hum_sous_arbre > 90.0)
        vent_sechant = vent_global > 30.0

        if condition_favorable_tavelure:
            if vent_sechant:
                logger.debug(f"[{self.nom_verger}] Risque potentiel de tavelure détecté, mais annulé par un vent séchant de {vent_global} km/h.")
            else:
                alertes['risque_tavelure'] = True
                logger.warning(f"[{self.nom_verger}] ALERTE TAVELURE : Conditions très favorables au développement du champignon. Température: {temp_sous_arbre}°C, Humidité: {hum_sous_arbre}%, Vent: {vent_global} km/h.")

        # Alerte irrigation: Température sous arbre > 35°C ou ET0 > 3.0 mm/h
        if (temp_sous_arbre > 35.0) or (et0_global > 3.0):
            alertes['alerte_irrigation'] = True
            logger.warning(f"[{self.nom_verger}] ALERTE IRRIGATION : Stress hydrique imminent détecté. Température sous arbre: {temp_sous_arbre}°C, ET0: {et0_global} mm/h.")

        # Alerte coup de soleil: Température > 40°C et ciel dégagé ou ensoleillé
        if temp_sous_arbre > 40.0 and ('ciel dégagé' in meteo_globale or 'ensoleillé' in meteo_globale):
            alertes['alerte_coup_de_soleil'] = True
            logger.critical(f"[{self.nom_verger}] ALERTE COUP DE SOLEIL : Risque de brûlure des fruits. Température extrême: {temp_sous_arbre}°C avec conditions ensoleillées/dégagées.")

        return alertes


def charger_donnees_gsp6(fichier_excel: str) -> pd.DataFrame:
    df = pd.read_excel(fichier_excel, sheet_name='Tableau de données', decimal=',')
    df = df[['Temps', 'Température°C', 'Humidité%RH']].copy()
    df = df.rename(columns={'Temps': 'datetime'})
    df['datetime'] = pd.to_datetime(df['datetime'], format='%d/%m/%Y %H:%M:%S')
    return df


def charger_donnees_doula_pdf(fichier_pdf: str) -> pd.DataFrame:
    liste_donnees = []
    with pdfplumber.open(fichier_pdf) as pdf:
        for page in pdf.pages:
            texte = page.extract_text()
            if not texte:
                continue
            for ligne in texte.split('\n'):
                ligne_nettoyee = ligne.strip()
                parts = ligne_nettoyee.split(' ')
                if len(parts) >= 7 and parts[0].count('/') == 2 and ':' in parts[1]:
                    try:
                        datetime_str = f"{parts[0]} {parts[1]}"
                        vent = float(parts[4].replace(',', '.'))
                        et0 = float(parts[-1].replace(',', '.'))
                        meteo = ' '.join(parts[5:-2])
                        liste_donnees.append({
                            'datetime': datetime_str,
                            'vent': vent,
                            'et0': et0,
                            'meteo': meteo
                        })
                    except Exception:
                        pass
    df = pd.DataFrame(liste_donnees)
    df['datetime'] = pd.to_datetime(df['datetime'], format='%d/%m/%Y %H:%M:%S')
    return df


if __name__ == '__main__':
    import os
    analyseur = AnalyseurVerger('Verger Principal - Analyse Croisée')
    
    fichier_excel_gsp6 = 'GSP-6_20260718-1233.xls'
    fichier_pdf_doula = 'Doula Agri-Manager.pdf'
    
    print("--- Chargement des données GSP-6 et Doula PDF ---")
    if not (os.path.exists(fichier_excel_gsp6) and os.path.exists(fichier_pdf_doula)):
        print("Erreur : Un des fichiers de données est manquant.")
        exit(1)
        
    df_gsp = charger_donnees_gsp6(fichier_excel_gsp6)
    print(f"Chargement GSP-6 réussi : {len(df_gsp)} lignes trouvées.")
    
    df_doula = charger_donnees_doula_pdf(fichier_pdf_doula)
    print(f"Chargement Doula PDF réussi : {len(df_doula)} lignes valides trouvées.")
    
    # Tri temporel des DataFrames
    df_gsp = df_gsp.sort_values("datetime")
    df_doula = df_doula.sort_values("datetime")
    
    # Fusion temporelle par la date exacte la plus proche
    df_fusionne = pd.merge_asof(df_gsp, df_doula, on="datetime", direction="nearest")
    
    # Suivi des statistiques pour le rapport de saison
    total_lignes = len(df_fusionne)
    total_tavelure = 0
    total_irrigation = 0
    total_coup_de_soleil = 0
    
    # 1. Crée une liste vide pour stocker les alertes coup de soleil
    lignes_soleil = []
    
    print("\n--- Début de l'analyse croisée ---")
    for idx, row in df_fusionne.iterrows():
        gsp6_data = {
            'temperature': row['Température°C'],
            'humidite': row['Humidité%RH']
        }
        doula_data = {
            'vitesse_vent': row['vent'],
            'et0': row['et0'],
            'condition_meteo': row['meteo']
        }
        
        alertes = analyseur.analyser_risques(gsp6_data, doula_data)
        
        # 2. Si l'alerte coup de soleil est active, enregistrer les détails
        if alertes.get('alerte_coup_de_soleil'):
            total_coup_de_soleil += 1
            lignes_soleil.append({
                'datetime': row['datetime'],
                'temperature': row['Température°C'],
                'humidite': row['Humidité%RH'],
                'meteo': row['meteo'],
                'et0': row['et0']
            })
            
        if alertes.get('risque_tavelure'):
            total_tavelure += 1
        if alertes.get('alerte_irrigation'):
            total_irrigation += 1
            
        # Affichage des 15 premiers croisements pour contrôle
        if idx < 15:
            print(f"\n[Ligne {idx + 1}] Croisement des données ({row['datetime']}):")
            print(f"  GSP-6  -> Température: {gsp6_data['temperature']}°C, Humidité: {gsp6_data['humidite']}%")
            print(f"  Doula  -> Vent: {doula_data['vitesse_vent']} km/h, ET0: {doula_data['et0']} mm/h, Condition: '{doula_data['condition_meteo']}'")
            print(f"  Alertes : {alertes}")
            
    print("\n==============================================")
    print("               RAPPORT DE SAISON              ")
    print("==============================================")
    print(f"Nombre total de points analysés : {total_lignes}")
    print(f"Alertes Risque Tavelure        : {total_tavelure}")
    print(f"Alertes Irrigation             : {total_irrigation}")
    print(f"Alertes Coup de Soleil         : {total_coup_de_soleil}")
    print("==============================================")
    
    # 3. Exportation des alertes de coups de soleil en fichier Excel
    if lignes_soleil:
        df_soleil = pd.DataFrame(lignes_soleil)
        df_soleil.to_excel("Rapport_Coups_De_Soleil.xlsx", engine="openpyxl", index=False)
        print("Fichier 'Rapport_Coups_De_Soleil.xlsx' créé avec succès !")
