#!/usr/bin/env python
# coding: utf-8

import os
import time
import spotipy
import numpy as np
import pandas as pd
from fuzzywuzzy import fuzz
import re
from spotipy.oauth2 import SpotifyClientCredentials
import Send_mail_text as sms
import warnings
warnings.filterwarnings("ignore")

from datetime import date, timedelta, datetime
import traceback
from sklearn.preprocessing import MinMaxScaler
from sklearn.cluster import KMeans

# --------------------- SPOTIFY API SETUP ---------------------

spotify_credentials = [
    {'client_id': '', 'client_secret': ''},
    {'client_id': '', 'client_secret': ''},
    # Add more keys if available
]

class SpotifyAPIKeyRotator:
    def __init__(self, credentials):
        self.credentials = credentials
        self.current_index = 0
        self.sp = None
        self.authenticate_spotify()

    def authenticate_spotify(self):
        current_credentials = self.credentials[self.current_index]
        print("\nUsing Spotify Credentials Set:", self.current_index + 1)
        client_credentials_manager = SpotifyClientCredentials(
            client_id=current_credentials['client_id'],
            client_secret=current_credentials['client_secret']
        )
        self.sp = spotipy.Spotify(client_credentials_manager=client_credentials_manager)

    def rotate_credentials(self):
        self.current_index = (self.current_index + 1) % len(self.credentials)
        self.authenticate_spotify()


# --------------------- HELPER FUNCTIONS ---------------------

def print_bold(message):
    print(f"{message}")

def Find_last_Csv(path):
    latest_file_path = None
    try:
        files = [
            (os.path.join(path, f), os.path.getmtime(os.path.join(path, f)))
            for f in os.listdir(path)
            if f.endswith(".xlsx")
        ]
        if files:
            files.sort(key=lambda x: x[1], reverse=True)
            latest_file_path = files[0][0]
        else:
            print("No files found in the directory.")
    except Exception as e:
        print(f"Error finding latest file: {e}")
        traceback.print_exc()
    return latest_file_path


# --------------------- CLUSTER FEATURES ---------------------

def cluster_features(audio_features):
    for col in audio_features.columns:
        if audio_features[col].dtype == 'O':
            audio_features[col] = audio_features[col].fillna('unavailable')

    if audio_features.empty:
        raise ValueError("Input DataFrame is empty.")
    if audio_features.isnull().values.any():
        raise ValueError("Input DataFrame contains missing values.")

    Clustered_Audio_Features = audio_features.copy()
    feature_sets = [
        ['Loudness', 'Energy', 'Valence', 'Instrumentalness'],
        ['Acousticness', 'Instrumentalness'],
        ['Speechiness', 'Valence', 'Instrumentalness', 'Energy'],
        ['Valence', 'Energy', 'Speechiness'],
        ['Loudness', 'Energy', 'Valence'],
        ['Acousticness'],
        ['Speechiness', 'Valence', 'Energy'],
        ['Valence', 'Tempo', 'Energy', 'Mode', 'Acousticness', 'Instrumentalness'],
        ['Tempo', 'Energy', 'Valence', 'Danceability'],
        ['Speechiness', 'Energy', 'Valence', 'Danceability'],
        ['Acousticness', 'Loudness', 'Tempo', 'Valence']
    ]

    print_bold("Processing Feature Sets...")
    for i, features in enumerate(feature_sets):
        df_subset = Clustered_Audio_Features[features]
        scaler = MinMaxScaler()
        normalized_data = scaler.fit_transform(df_subset)
        kmeans = KMeans(n_clusters=3, random_state=42)
        Clustered_Audio_Features[f"Cluster_{i+1}"] = kmeans.fit_predict(normalized_data)

    Clustered_Audio_Features['Timestamp'] = datetime.now()

    output_dir = "Spotify_Clustered_Audio_Features"
    os.makedirs(output_dir, exist_ok=True)
    filename = f"Clustered_Audio_Features_{datetime.now().strftime('%B_%Y')}.xlsx"
    output_path = os.path.join(output_dir, filename)
    Clustered_Audio_Features.to_excel(output_path, index=False)

    print("Feature clustering completed and saved to:", output_path)
    return Clustered_Audio_Features


# --------------------- FETCH AUDIO FEATURES ---------------------

def fetch_audio_features(track_ids, df_songs, filtered_counts):
    audio_features_data = []
    print_bold("Extracting Audio Features...")

    for track_id in track_ids:
        try:
            if track_id != 99999:
                features = key_rotator.sp.audio_features(track_id)[0]
                if features:
                    audio_features_data.append({
                        'Track ID': track_id,
                        'Danceability': features.get('danceability', 99999),
                        'Energy': features.get('energy', 99999),
                        'Acousticness': features.get('acousticness', 99999),
                        'Duration (ms)': features.get('duration_ms', 99999),
                        'Instrumentalness': features.get('instrumentalness', 99999),
                        'Key': features.get('key', 99999),
                        'Liveness': features.get('liveness', 99999),
                        'Loudness': features.get('loudness', 99999),
                        'Mode': features.get('mode', 99999),
                        'Speechiness': features.get('speechiness', 99999),
                        'Tempo': features.get('tempo', 99999),
                        'Time Signature': features.get('time_signature', 99999),
                        'Track Href': features.get('track_href', 99999),
                        'Valence': features.get('valence', 99999)
                    })
        except spotipy.SpotifyException as e:
            if e.http_status in [429, 401]:
                print("Rate limit/auth error, rotating credentials...")
                key_rotator.rotate_credentials()
            else:
                print(f"Error for track {track_id}: {e}")

    print("Audio feature extraction completed.")
    audio_features = pd.DataFrame(audio_features_data)
    audio_features['Artists'] = audio_features['Track ID'].map(df_songs.set_index('TrackID')['Artists'])
    audio_features['Occurrences'] = audio_features['Track ID'].map(filtered_counts.set_index('TrackID')['Occurrences'])
    audio_features['Release_Date'] = audio_features['Track ID'].map(df_songs.set_index('TrackID')['ReleaseDate'])
    return audio_features


# --------------------- PLAYLIST EXTRACTION ---------------------

def get_playlist_id(queries):
    tamil_terms = ['tamil', 'kollywood', 'madras', 'chennai']
    exclude_terms = ['odia', 'hindi', 'english', 'malayalam', 'telugu', 'gujarati', 'bengali', 'kannada']
    playlist_info = []

    print_bold("Retrieving Tamil Playlists...")

    for query in queries:
        results = key_rotator.sp.search(q=query, type='playlist', market='IN', limit=5)
        for playlist in results['playlists']['items']:
            name = playlist['name']
            if (any(term in name.lower() for term in tamil_terms) and
                not any(ex in name.lower() for ex in exclude_terms)):
                playlist_info.append({
                    'PlaylistID': playlist['id'],
                    'PlaylistName': name,
                    'NumSongs': playlist['tracks']['total'],
                    'Timestamp': datetime.now()
                })

    playlist_df = pd.DataFrame(playlist_info).drop_duplicates(subset='PlaylistID')
    print("Tamil playlist retrieval completed. Found:", len(playlist_df))
    os.makedirs("Spotify_Playlist_Ids", exist_ok=True)
    playlist_df.to_excel("Spotify_Playlist_Ids/Tamil_Playlist_Ids.xlsx", index=False)
    return playlist_df


# --------------------- MAIN PIPELINE ---------------------

def get_main(queries):
    if not isinstance(queries, list):
        raise ValueError("Queries must be a list.")

    try:
        playlist_df = get_playlist_id(queries)
        print_bold("✅ Playlist IDs Retrieved")

        # Extract Playlist Tracks
        track_ids = []
        df_songs = pd.DataFrame({'TrackID': [], 'Artists': [], 'ReleaseDate': []})
        filtered_counts = pd.DataFrame({'TrackID': [], 'Occurrences': []})

        # Fetch Audio Features
        audio_features = fetch_audio_features(track_ids, df_songs, filtered_counts)
        print_bold("✅ Audio Features Retrieved")

        cluster_features(audio_features)
        print_bold("✅ Clustering Completed")

        subject = "Tamil Spotify Scraping Successful"
        output = "Scraping Success"
    except Exception as e:
        print_bold(f"Error: {e}")
        subject = "Tamil Spotify Scraping Failed"
        output = f"Scraping Failed: {e}"

    # Send email notification
    sender_email = "example@gmail.com"
    sender_password = "yourpassword"
    recipient_emails = ["recipient@example.com"]
    sms.send_mail_alert(subject, output, sender_email, sender_password, recipient_emails)


# --------------------- EXECUTION ---------------------

if __name__ == "__main__":
    key_rotator = SpotifyAPIKeyRotator(spotify_credentials)
    df_queries = pd.read_excel("Queries_Tamil.xlsx")
    queries = df_queries["Queries"].tolist()
    get_main(queries)
