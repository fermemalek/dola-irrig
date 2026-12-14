import streamlit as st
import pandas as pd
import pdfplumber
import plotly.express as px
import plotly.graph_objects as go
from typing import Dict, Any
import os

# Configure the page
st.set_page_config(page_title="Dola Irrig", layout="wide")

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
            if not vent_sechant:
                alertes['risque_tavelure'] = True

        # Alerte irrigation: Température sous arbre > 35°C ou ET0 > 3.0 mm/h
        if (temp_sous_arbre > 35.0) or (et0_global > 3.0):
            alertes['alerte_irrigation'] = True

        # Alerte coup de soleil: Température > 40°C et ciel dégagé ou ensoleillé
        if temp_sous_arbre > 40.0 and ('ciel dégagé' in meteo_globale or 'ensoleillé' in meteo_globale):
            alertes['alerte_coup_de_soleil'] = True

        return alertes


@st.cache_data
def charger_fichiers_gsp_multi(fichiers) -> pd.DataFrame:
    dfs = []
    for f in fichiers:
        df = pd.read_excel(f, sheet_name='Tableau de données', decimal=',')
        df = df[['Temps', 'Température°C', 'Humidité%RH']].copy()
        df = df.rename(columns={'Temps': 'datetime'})
        df['datetime'] = pd.to_datetime(df['datetime'], format='%d/%m/%Y %H:%M:%S', errors='coerce')
        df = df.dropna(subset=['datetime'])
        dfs.append(df)
        
    if not dfs:
        return pd.DataFrame(columns=['datetime', 'Température°C', 'Humidité%RH'])
        
    df_merged = pd.concat(dfs, ignore_index=True)
    df_merged = df_merged.sort_values("datetime")
    return df_merged



@st.cache_data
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


def main():
    st.title("🍎 Dola Irrig - Tableau de Bord Verger")
    
    # 1. WIDGET D'IMPORT MULTIPLE
    fichiers_gsp = st.file_uploader(
        "Téléchargez vos fichiers GSP-6 (vous pouvez en sélectionner plusieurs)", 
        type=['xls', 'xlsx'], 
        accept_multiple_files=True
    )
    
    fichier_pdf_doula = 'Doula Agri-Manager.pdf'
    
    if not os.path.exists(fichier_pdf_doula):
        st.error("Erreur : Le fichier 'Doula Agri-Manager.pdf' est manquant.")
        return

    if not fichiers_gsp:
        st.info("Veuillez charger au moins un fichier GSP-6 pour afficher le tableau de bord.")
        return

    # Charger les données
    df_gsp = charger_fichiers_gsp_multi(fichiers_gsp)
    df_doula = charger_donnees_doula_pdf(fichier_pdf_doula)
    
    # Tri temporel
    df_gsp = df_gsp.sort_values("datetime")
    df_doula = df_doula.sort_values("datetime")
    
    # Fusion asof
    df_fusionne = pd.merge_asof(df_gsp, df_doula, on="datetime", direction="nearest")
    
    # Lancement de l'analyse
    analyseur = AnalyseurVerger()
    
    # Ajouter des colonnes pour les alertes
    df_fusionne['alerte_coup_de_soleil'] = False
    df_fusionne['alerte_tavelure'] = False
    df_fusionne['alerte_irrigation'] = False
    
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
        
        df_fusionne.at[idx, 'alerte_coup_de_soleil'] = alertes['alerte_coup_de_soleil']
        df_fusionne.at[idx, 'alerte_tavelure'] = alertes['risque_tavelure']
        df_fusionne.at[idx, 'alerte_irrigation'] = alertes['alerte_irrigation']

    # 2. LOGIQUE DE FILTRAGE TEMPOREL
    st.write("---")
    st.subheader("📅 Période d'Analyse")
    
    col_t1, col_t2 = st.columns(2)
    with col_t1:
        periode_type = st.selectbox("Période d'analyse :", ["Par Jour", "Par Semaine", "Par Mois"])
    
    if periode_type == "Par Jour":
        liste_options = sorted(df_fusionne['datetime'].dt.date.unique())
        with col_t2:
            choix = st.selectbox("Sélectionnez le jour :", options=liste_options)
        df_filtre_periode = df_fusionne[df_fusionne['datetime'].dt.date == choix].copy()
    elif periode_type == "Par Semaine":
        liste_options = sorted(df_fusionne['datetime'].dt.to_period('W').unique())
        with col_t2:
            choix = st.selectbox("Sélectionnez la semaine :", options=liste_options, format_func=lambda x: str(x))
        df_filtre_periode = df_fusionne[df_fusionne['datetime'].dt.to_period('W') == choix].copy()
    else: # Par Mois
        liste_options = sorted(df_fusionne['datetime'].dt.to_period('M').unique())
        with col_t2:
            choix = st.selectbox("Sélectionnez le mois :", options=liste_options, format_func=lambda x: str(x))
        df_filtre_periode = df_fusionne[df_fusionne['datetime'].dt.to_period('M') == choix].copy()

    # 3. LE NOUVEAU MENU (Sélection des modules d'analyse)
    st.write("---")
    st.subheader("🛠️ Menu d'Analyse à la Carte")
    
    modules_disponibles = [
        "🧪 Alertes Tavelure", 
        "🔥 Pics de Chaleur", 
        "🧊 Efficacité Brumisateur", 
        "💧 Alertes Irrigation"
    ]
    
    modules_selectionnes = st.multiselect(
        "Sélectionnez les analyses à afficher :", 
        options=modules_disponibles, 
        default=modules_disponibles
    )
    
    if not modules_selectionnes:
        st.info("Veuillez sélectionner au moins un module d'analyse.")
        return

    # Compteurs recalculés sur la période filtrée
    total_tavelure = df_filtre_periode['alerte_tavelure'].sum()
    total_irrigation = df_filtre_periode['alerte_irrigation'].sum()
    total_coup_de_soleil = df_filtre_periode['alerte_coup_de_soleil'].sum()

    # Affichage dynamique des indicateurs clés (KPI)
    kpi_modules = [m for m in modules_selectionnes if m in ["🧪 Alertes Tavelure", "🔥 Pics de Chaleur", "💧 Alertes Irrigation"]]
    
    if kpi_modules:
        cols = st.columns(len(kpi_modules))
        for idx, mod in enumerate(kpi_modules):
            with cols[idx]:
                if mod == "🧪 Alertes Tavelure":
                    st.markdown(
                        f"""
                        <div style="background-color: #fef9e7; padding: 20px; border-radius: 10px; border-left: 8px solid #f1c40f;">
                            <h4 style="color: #d4ac0d; margin: 0;">⚠️ Risque Tavelure</h4>
                            <p style="font-size: 32px; font-weight: bold; margin: 5px 0 0 0; color: #9a7d0a;">{total_tavelure}</p>
                        </div>
                        """, 
                        unsafe_allow_html=True
                    )
                elif mod == "💧 Alertes Irrigation":
                    st.markdown(
                        f"""
                        <div style="background-color: #ebf5fb; padding: 20px; border-radius: 10px; border-left: 8px solid #3498db;">
                            <h4 style="color: #2980b9; margin: 0;">💧 Alerte Irrigation</h4>
                            <p style="font-size: 32px; font-weight: bold; margin: 5px 0 0 0; color: #1f618d;">{total_irrigation}</p>
                        </div>
                        """, 
                        unsafe_allow_html=True
                    )
                elif mod == "🔥 Pics de Chaleur":
                    st.markdown(
                        f"""
                        <div style="background-color: #fdf2e9; padding: 20px; border-radius: 10px; border-left: 8px solid #e67e22;">
                            <h4 style="color: #d35400; margin: 0;">🔥 Coup de Soleil</h4>
                            <p style="font-size: 32px; font-weight: bold; margin: 5px 0 0 0; color: #a04000;">{total_coup_de_soleil}</p>
                        </div>
                        """, 
                        unsafe_allow_html=True
                    )
    st.write("")

    # --- BLOC : PICS DE CHALEUR ---
    if "🔥 Pics de Chaleur" in modules_selectionnes:
        st.write("---")
        st.subheader("📈 Température sous frondaison et alertes Coup de Soleil")
        fig1 = px.line(df_filtre_periode, x='datetime', y='Température°C', labels={'Température°C': 'Température (°C)', 'datetime': 'Date'}, title=f"Évolution de la température - Période: {choix}")
        fig1.update_traces(line_color='#e67e22')
        
        # Points d'alertes Coups de Soleil
        df_soleil = df_filtre_periode[df_filtre_periode['alerte_coup_de_soleil']]
        if not df_soleil.empty:
            fig1.add_trace(
                go.Scatter(
                    x=df_soleil['datetime'], 
                    y=df_soleil['Température°C'], 
                    mode='markers', 
                    marker=dict(color='red', size=10, symbol='circle'),
                    name="Alerte Coup de Soleil"
                )
            )
        st.plotly_chart(fig1, use_container_width=True)

    # --- BLOC : RISK TAVELURE ---
    if "🧪 Alertes Tavelure" in modules_selectionnes:
        st.write("---")
        st.subheader("💧 Humidité sous frondaison et alertes Tavelure")
        fig2 = px.line(df_filtre_periode, x='datetime', y='Humidité%RH', labels={'Humidité%RH': 'Humidité (%RH)', 'datetime': 'Date'}, title=f"Évolution de l'humidité - Période: {choix}")
        fig2.update_traces(line_color='#2ecc71')
        
        # Points d'alertes Tavelure
        df_tavelure = df_filtre_periode[df_filtre_periode['alerte_tavelure']]
        if not df_tavelure.empty:
            fig2.add_trace(
                go.Scatter(
                    x=df_tavelure['datetime'], 
                    y=df_tavelure['Humidité%RH'], 
                    mode='markers', 
                    marker=dict(color='purple', size=10, symbol='x'),
                    name="Risque Tavelure"
                )
            )
        st.plotly_chart(fig2, use_container_width=True)

    # --- BLOC : ALERTES IRRIGATION ---
    if "💧 Alertes Irrigation" in modules_selectionnes:
        st.write("---")
        st.subheader("💧 Suivi des Alertes Irrigation (Température > 35°C ou ET0 > 3.0 mm/h)")
        df_irrigation = df_filtre_periode[df_filtre_periode['alerte_irrigation']]
        if not df_irrigation.empty:
            st.warning(f"Il y a {len(df_irrigation)} alertes d'irrigation sur cette période.")
            st.dataframe(df_irrigation[['datetime', 'Température°C', 'Humidité%RH', 'vent', 'et0', 'meteo']].rename(columns={
                'datetime': 'Date/Heure',
                'Température°C': 'Température (°C)',
                'Humidité%RH': 'Humidité (%RH)',
                'vent': 'Vent (km/h)',
                'et0': 'ET0 (mm/h)',
                'meteo': 'Météo'
            }))
        else:
            st.success("Aucune alerte d'irrigation sur la période sélectionnée.")

    # --- BLOC : EFFICACITÉ BRUMISATEUR ---
    if "🧊 Efficacité Brumisateur" in modules_selectionnes:
        st.write("---")
        st.subheader("🧊 Analyse d'Efficacité du Brumisateur")
        
        if periode_type == "Par Jour":
            df_jour = df_filtre_periode.copy()
            
            # Repères temporels pour les filtres
            t_1000 = pd.to_datetime('10:00:00').time()
            t_1055 = pd.to_datetime('10:55:00').time()
            t_1100 = pd.to_datetime('11:00:00').time()
            t_1600 = pd.to_datetime('16:00:00').time()
            t_1630 = pd.to_datetime('16:30:00').time()
            
            # DataFrame filtré entre 10:00 et 16:30
            df_filtré = df_jour[(df_jour['datetime'].dt.time >= t_1000) & (df_jour['datetime'].dt.time <= t_1630)]
            
            # Calcul de l'humidité moyenne de référence (10h00 - 10h55)
            df_ref = df_jour[(df_jour['datetime'].dt.time >= t_1000) & (df_jour['datetime'].dt.time <= t_1055)]
            ref_hum = df_ref['Humidité%RH'].mean()
            
            # Calcul de l'humidité moyenne pendant brumisation (11h00 - 16h00)
            df_during = df_jour[(df_jour['datetime'].dt.time >= t_1100) & (df_jour['datetime'].dt.time <= t_1600)]
            during_hum = df_during['Humidité%RH'].mean()
            
            # Gain d'humidité
            gain_hum = during_hum - ref_hum if (not pd.isna(during_hum) and not pd.isna(ref_hum)) else None
            
            # Affichage des métriques
            col_m1, col_m2, col_m3 = st.columns(3)
            with col_m1:
                st.metric(label="Humidité Référence (10h-10h55)", value=f"{ref_hum:.2f} %" if not pd.isna(ref_hum) else "N/A")
            with col_m2:
                st.metric(label="Humidité Pendant (11h-16h)", value=f"{during_hum:.2f} %" if not pd.isna(during_hum) else "N/A")
            with col_m3:
                st.metric(label="Gain d'Humidité", value=f"{gain_hum:+.2f} %" if gain_hum is not None else "N/A")
                
            # Création du graphique Plotly pour la journée sélectionnée
            fig_brum = px.line(
                df_filtré, 
                x='datetime', 
                y='Humidité%RH', 
                labels={'Humidité%RH': 'Humidité (%)', 'datetime': 'Temps'},
                title=f"Évolution de l'humidité le {choix} (10h00 - 16h30)"
            )
            
            # Ligne de référence horizontale pointillée
            if not pd.isna(ref_hum):
                fig_brum.add_hline(
                    y=ref_hum, 
                    line_dash="dash", 
                    line_color="gray", 
                    annotation_text="Référence (10h-10h55)",
                    annotation_position="bottom right"
                )
                
            st.plotly_chart(fig_brum, use_container_width=True)
            st.caption("Les pics réguliers toutes les 30 minutes confirment le bon fonctionnement des cycles. La ligne pointillée montre le niveau d'humidité naturel avant brumisation.")
            
        else: # Par Semaine ou Par Mois
            # Calculer le gain d'humidité moyen pour chaque jour de cette période
            jours_periode = sorted(df_filtre_periode['datetime'].dt.date.unique())
            gains_jours = []
            
            t_1000 = pd.to_datetime('10:00:00').time()
            t_1055 = pd.to_datetime('10:55:00').time()
            t_1100 = pd.to_datetime('11:00:00').time()
            t_1600 = pd.to_datetime('16:00:00').time()
            
            for jour in jours_periode:
                df_j = df_filtre_periode[df_filtre_periode['datetime'].dt.date == jour]
                
                ref_hum = df_j[(df_j['datetime'].dt.time >= t_1000) & (df_j['datetime'].dt.time <= t_1055)]['Humidité%RH'].mean()
                during_hum = df_j[(df_j['datetime'].dt.time >= t_1100) & (df_j['datetime'].dt.time <= t_1600)]['Humidité%RH'].mean()
                
                if not pd.isna(ref_hum) and not pd.isna(during_hum):
                    gain = during_hum - ref_hum
                    gains_jours.append({'Jour': str(jour), "Gain d'Humidité (%)": gain})
                    
            if gains_jours:
                df_gains = pd.DataFrame(gains_jours)
                fig_bar = px.bar(
                    df_gains,
                    x='Jour',
                    y="Gain d'Humidité (%)",
                    title=f"Gain d'Humidité Moyen par Jour pour la période : {choix}",
                    labels={"Gain d'Humidité (%)": "Gain d'Humidité (%)", 'Jour': 'Jour'}
                )
                fig_bar.update_traces(marker_color='#3498db')
                st.plotly_chart(fig_bar, use_container_width=True)
                st.caption("Ce graphique montre le gain moyen d'humidité apporté par le brumisateur pour chaque journée de la période sélectionnée.")
            else:
                st.warning("Données insuffisantes pour calculer le gain d'humidité sur cette période.")

    # Bouton de téléchargement du rapport Excel
    st.write("---")
    st.subheader("📥 Téléchargements")
    if os.path.exists("Rapport_Coups_De_Soleil.xlsx"):
        with open("Rapport_Coups_De_Soleil.xlsx", "rb") as file:
            st.download_button(
                label="📥 Télécharger le Rapport Coups de Soleil (Excel)",
                data=file,
                file_name="Rapport_Coups_De_Soleil.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )
    else:
        st.warning("Le fichier 'Rapport_Coups_De_Soleil.xlsx' n'est pas encore disponible sur le serveur.")

if __name__ == '__main__':
    main()
