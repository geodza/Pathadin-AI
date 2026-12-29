"""Operator interface labels only. Persist source values independently of UI language."""

LANGUAGES = {
    "en": "English",
    "et": "Eesti",
    "ru": "Русский",
    "ka": "ქართული",
    "de": "Deutsch",
    "fr": "Français",
    "es": "Español",
    "it": "Italiano",
}

# Columns follow LANGUAGES order. The English label doubles as the lookup key.
_LABELS = """
All classes|Kõik klassid|Все классы|ყველა კლასი|Alle Klassen|Toutes les classes|Todas las clases|Tutte le classi
Overlay strength|Ülekatte tugevus|Сила наложения|ფენის ინტენსივობა|Überlagerungsstärke|Intensité du calque|Intensidad de capa|Intensità livello
Test fields|Testväljad|Поля проверки|სატესტო ველები|Testfelder|Champs de test|Campos de prueba|Campi di prova
Train from masks|Õpeta maskide abil|Обучить на масках|სწავლება ნიღბებით|Mit Masken trainieren|Entraîner avec des masques|Entrenar con máscaras|Addestra con maschere
Reviewed masks|Kontrollitud maskid|Проверенные маски|შემოწმებული ნიღბები|Geprüfte Masken|Masques vérifiés|Máscaras revisadas|Maschere verificate
Foreground|Esiplaan|Передний план|წინა პლანი|Vordergrund|Premier plan|Primer plano|Primo piano
Background|Taust|Фон|ფონი|Hintergrund|Arrière-plan|Fondo|Sfondo
Train model|Õpeta mudelit|Обучить модель|მოდელის სწავლება|Modell trainieren|Entraîner le modèle|Entrenar modelo|Addestra modello
First save a guided mask or a brush correction.|Salvesta esmalt juhitud mask või pintsliparandus.|Сначала сохраните маску по точкам или правку кистью.|ჯერ შეინახეთ ნიღაბი ან ფუნჯით შესწორებული ვერსია.|Zuerst eine geführte Maske oder eine Pinselkorrektur speichern.|Enregistrez un masque guidé ou une correction au pinceau.|Guarda primero una máscara guiada o una corrección con pincel.|Salva prima una maschera guidata o una correzione a pennello.
Choose one reviewed mask per field. Keep test cases separate.|Vali üks kontrollitud mask välja kohta. Hoia testjuhud eraldi.|Выберите одну проверенную маску на поле. Оставьте тестовые случаи отдельно.|აირჩიეთ თითო ველზე ერთი შემოწმებული ნიღაბი. სატესტო შემთხვევები გამოყავით.|Pro Feld eine geprüfte Maske wählen. Testfälle getrennt halten.|Choisissez un masque vérifié par champ. Gardez les cas de test à part.|Elige una máscara revisada por campo. Separa los casos de prueba.|Scegli una maschera verificata per campo. Separa i casi di test.
Model name|Mudeli nimi|Название модели|მოდელის სახელი|Modellname|Nom du modèle|Nombre del modelo|Nome del modello
Training history|Õppeajalugu|История обучения|სწავლების ისტორია|Trainingsverlauf|Historique de l’entraînement|Historial de entrenamiento|Cronologia di addestramento
Workflows|Töövood|Сценарии|სამუშაო პროცესები|Abläufe|Flux de travail|Flujos de trabajo|Flussi di lavoro
New workflow|Uus töövoog|Новый сценарий|ახალი სამუშაო პროცესი|Neuer Ablauf|Nouveau flux|Nuevo flujo|Nuovo flusso
Add step|Lisa samm|Добавить шаг|ნაბიჯის დამატება|Schritt hinzufügen|Ajouter une étape|Añadir paso|Aggiungi passaggio
Step|Samm|Шаг|ნაბიჯი|Schritt|Étape|Paso|Passaggio
Select two to eight steps. Each region uses the same steps.|Vali kaks kuni kaheksa sammu. Igas piirkonnas kasutatakse samu samme.|Выберите от двух до восьми шагов. Для каждой области используется одна последовательность.|აირჩიეთ ორიდან რვამდე ნაბიჯი. ყველა უბანზე იგივე ნაბიჯები შესრულდება.|Zwei bis acht Schritte auswählen. Alle Regionen nutzen dieselben Schritte.|Choisissez deux à huit étapes communes à toutes les régions.|Elige de dos a ocho pasos para todas las regiones.|Scegli da due a otto passaggi per tutte le regioni.
Use saved protocols or the presets below.|Kasuta salvestatud protokolle või allolevaid eelseadeid.|Используйте сохранённые протоколы или шаблоны ниже.|გამოიყენეთ შენახული პროტოკოლები ან ქვემოთ მოცემული შაბლონები.|Gespeicherte Protokolle oder Vorlagen verwenden.|Utilisez les protocoles enregistrés ou les préréglages.|Usa protocolos guardados o los ajustes siguientes.|Usa protocolli salvati o le opzioni seguenti.
Metadata|Metaandmed|Метаданные|მეტამონაცემები|Metadaten|Métadonnées|Metadatos|Metadati
Slide metadata repeats for each region.|Klaasi metaandmed korduvad igas piirkonnas.|Метаданные стекла повторяются для каждой области.|სლაიდის მეტამონაცემები თითოეული უბნისთვის მეორდება.|Objektträgerdaten wiederholen sich pro Region.|Les métadonnées de la lame se répètent par région.|Los metadatos de la lámina se repiten en cada región.|I metadati del vetrino si ripetono per ogni regione.
Review queue|Ülevaatusjärjekord|Очередь проверки|შემოწმების რიგი|Prüfliste|File de révision|Cola de revisión|Coda di revisione
Guided mask|Juhitud mask|Маска по точкам|ნიღაბი წერტილებით|Geführte Maske|Masque guidé|Máscara guiada|Maschera guidata
Morphology|Morfoloogia|Морфология|მორფოლოგია|Morphologie|Morphologie|Morfología|Morfologia
Label set|Märgendikogu|Набор меток|ნიშნების ნაკრები|Labelsatz|Jeu de labels|Conjunto de etiquetas|Gruppo di etichette
New label set|Uus märgendikogu|Новый набор меток|ნიშნების ახალი ნაკრები|Neuer Labelsatz|Nouveau jeu de labels|Nuevas etiquetas|Nuove etichette
Training|Õpe|Обучение|სწავლება|Training|Entraînement|Entrenamiento|Addestramento
Test cases|Testjuhud|Тестовые случаи|სატესტო შემთხვევები|Testfälle|Cas de test|Casos de prueba|Casi di test
Unlabelled|Märgendita|Без метки|ნიშნის გარეშე|Ohne Label|Sans label|Sin etiqueta|Senza etichetta
Labelled|Märgistatud|С меткой|მონიშნული|Mit Label|Avec label|Con etiqueta|Con etichetta
No case|Juhtumita|Без случая|შემთხვევის გარეშე|Ohne Fall|Sans cas|Sin caso|Senza caso
Train and rank|Õpeta ja järjesta|Обучить и упорядочить|სწავლება და დალაგება|Trainieren und ordnen|Entraîner et classer|Entrenar y ordenar|Addestra e ordina
Evaluate|Hinda|Оценить|შეფასება|Auswerten|Évaluer|Evaluar|Valuta
Show predictions|Kuva ennustused|Показать прогнозы|პროგნოზების ჩვენება|Vorhersagen zeigen|Voir les prédictions|Mostrar predicciones|Mostra previsioni
Reference|Võrdlusalus|Эталон|ეტალონი|Referenz|Référence|Referencia|Riferimento
Gap|Vahe|Разрыв|სხვაობა|Abstand|Écart|Margen|Margine
History|Ajalugu|История|ისტორია|Verlauf|Historique|Historial|Cronologia
Accuracy|Täpsus|Доля совпадений|სიზუსტე|Genauigkeit|Exactitude|Exactitud|Accuratezza
Save and next|Salvesta ja edasi|Сохранить и далее|შენახვა და შემდეგი|Speichern und weiter|Enregistrer et suivre|Guardar y seguir|Salva e continua
One class per line|Üks klass real|По одному классу на строку|თითო კლასი თითო ხაზზე|Eine Klasse pro Zeile|Une classe par ligne|Una clase por línea|Una classe per riga
Reserve entire cases before labelling. The split is fixed.|Eralda terved juhud enne märgistamist. Jaotus jääb püsima.|Отложите целые случаи до разметки. Разбиение фиксировано.|მონიშვნამდე გამოყავით სრული შემთხვევები. განაწილება ფიქსირებულია.|Ganze Fälle vor der Beschriftung reservieren. Die Aufteilung bleibt fest.|Réservez des cas entiers avant l’annotation. La répartition est fixe.|Reserva casos completos antes de etiquetar. La división es fija.|Riserva interi casi prima di annotare. La suddivisione è fissa.
Draw rectangular regions in Workspace first.|Joonista esmalt tööalal ristkülikud.|Сначала выделите прямоугольные области в рабочей зоне.|ჯერ სამუშაო სივრცეში დახაზეთ მართკუთხედები.|Zuerst Rechtecke im Arbeitsbereich zeichnen.|Tracez des rectangles dans l’espace de travail.|Dibuja rectángulos en el área de trabajo.|Disegna prima dei rettangoli nell’area di lavoro.
Export labelled images|Ekspordi märgistatud pildid|Экспорт изображений с метками|მონიშნული გამოსახულებების ექსპორტი|Beschriftete Bilder exportieren|Exporter les images annotées|Exportar imágenes etiquetadas|Esporta immagini annotate
Images and labels may contain identifiers. Export all labelled fields?|Pildid ja märgendid võivad sisaldada isikuandmeid. Eksportida kõik märgistatud väljad?|Изображения и метки могут содержать личные данные. Экспортировать все размеченные поля?|სურათები და ნიშნები შეიძლება შეიცავდეს პირად მონაცემებს. გავიტანოთ ყველა მონიშნული ველი?|Bilder und Labels können Kennungen enthalten. Alle beschrifteten Felder exportieren?|Les images et les labels peuvent contenir des identifiants. Exporter tous les champs annotés ?|Las imágenes y etiquetas pueden incluir identificadores. ¿Exportar todos los campos anotados?|Immagini ed etichette possono contenere dati identificativi. Esportare tutti i campi annotati?
Disagreements first, then the smallest top-two score gap in A.|Esmalt lahknevused, siis A kahe parima skoori väikseim vahe.|Сначала расхождения, затем наименьшая разница двух лучших оценок A.|ჯერ უთანხმოება, შემდეგ A-ს ორ საუკეთესო ქულას შორის უმცირესი სხვაობა.|Zuerst Abweichungen, dann kleinster Abstand der besten zwei Werte in A.|Désaccords puis plus faible écart entre les deux premiers scores de A.|Primero los desacuerdos y luego la menor diferencia entre las dos mejores puntuaciones de A.|Prima i disaccordi, poi il divario minimo tra i due punteggi più alti di A.
Local RGB classifier|Kohalik RGB klassifikaator|Локальный RGB-классификатор|ადგილობრივი RGB კლასიფიკატორი|Lokaler RGB-Klassifikator|Classificateur RVB local|Clasificador RGB local|Classificatore RGB locale
Test results|Testitulemused|Результаты теста|ტესტის შედეგები|Testergebnisse|Résultats du test|Resultados de prueba|Risultati del test
Mask comparison|Maskide võrdlus|Сравнение масок|ნიღბების შედარება|Maskenvergleich|Comparaison de masques|Comparar máscaras|Confronta maschere
Figure|Joonis|Иллюстрация|ილუსტრაცია|Abbildung|Figure|Figura|Figura
Library|Kogu|Библиотека|ბიბლიოთეკა|Bibliothek|Bibliothèque|Biblioteca|Libreria
Models|Mudelid|Модели|მოდელები|Modelle|Modèles|Modelos|Modelli
Analysis|Analüüs|Анализ|ანალიზი|Analyse|Analyse|Análisis|Analisi
Analysis builder|Analüüsi koostaja|Настройка анализа|ანალიზის შექმნა|Analyse erstellen|Créer une analyse|Crear análisis|Crea analisi
Annotations|Märkused|Разметка|ანოტაციები|Annotationen|Annotations|Anotaciones|Annotazioni
Compare slides|Võrdle preparaate|Сравнить слайды|სლაიდების შედარება|Schnitte vergleichen|Comparer les lames|Comparar láminas|Confronta vetrini
Evidence assistant|Tulemuste abiline|Помощник по результатам|მონაცემების ასისტენტი|Ergebnisassistent|Assistant de résultats|Asistente de resultados|Assistente risultati
Offline|Võrguta|Автономно|ოფლაინ|Offline|Hors ligne|Sin conexión|Offline
Offline settings|Võrguta töö seaded|Автономный режим|ოფლაინ პარამეტრები|Offline-Einstellungen|Réglages hors ligne|Ajustes sin conexión|Impostazioni offline
Show overlay|Kuva kiht|Показать слой|ფენის ჩვენება|Ebene anzeigen|Afficher le calque|Mostrar capa|Mostra livello
Manage models|Halda mudeleid|Управление моделями|მოდელების მართვა|Modelle verwalten|Gérer les modèles|Gestionar modelos|Gestisci modelli
Full screen|Täisekraan|Во весь экран|სრული ეკრანი|Vollbild|Plein écran|Pantalla completa|Schermo intero
Add folder|Lisa kaust|Добавить папку|საქაღალდის დამატება|Ordner hinzufügen|Ajouter un dossier|Añadir carpeta|Aggiungi cartella
Dark theme|Tume kujundus|Тёмная тема|მუქი თემა|Dunkles Design|Thème sombre|Tema oscuro|Tema scuro
Hide panels|Peida paneelid|Скрыть панели|პანელების დამალვა|Leisten ausblenden|Masquer les volets|Ocultar paneles|Nascondi pannelli
Recover workspace|Taasta tööruum|Восстановить рабочую область|სამუშაო სივრცის აღდგენა|Bereich wiederherstellen|Restaurer l’espace|Recuperar espacio|Ripristina area di lavoro
Recovery copies|Taastekoopiad|Копии для восстановления|აღდგენის ასლები|Sicherungskopien|Copies de secours|Copias de respaldo|Copie di ripristino
No recovery copies|Taastekoopiaid pole|Нет копий для восстановления|აღდგენის ასლები არ არის|Keine Sicherungskopien|Aucune copie de secours|Sin copias de respaldo|Nessuna copia di ripristino
Cloud providers and updates are disabled. Files and models stay local.|Pilveteenused ja värskendused on välja lülitatud. Failid ja mudelid jäävad seadmesse.|Облачные сервисы и обновления отключены. Файлы и модели остаются на устройстве.|ღრუბლოვანი სერვისები და განახლებები გამორთულია. ფაილები და მოდელები მოწყობილობაზე რჩება.|Cloud-Dienste und Updates sind deaktiviert. Dateien und Modelle bleiben lokal.|Services cloud et mises à jour désactivés. Les fichiers et modèles restent en local.|Servicios en la nube y actualizaciones desactivados. Los archivos y modelos se mantienen en el equipo.|Servizi cloud e aggiornamenti disattivati. File e modelli restano sul dispositivo.
Local copies include paths, notes and results. Cleared on a normal close.|Kohalikud koopiad sisaldavad failiteid, märkmeid ja tulemusi. Tavalisel sulgemisel need kustutatakse.|Копии содержат пути к файлам, заметки и результаты. При обычном выходе они удаляются.|ასლები შეიცავს ფაილების მისამართებს, შენიშვნებსა და შედეგებს. ჩვეულებრივი დახურვისას ისინი იშლება.|Lokale Kopien enthalten Pfade, Notizen und Ergebnisse. Beim normalen Beenden werden sie gelöscht.|Les copies contiennent les chemins, notes et résultats. Elles sont effacées à la fermeture normale.|Las copias incluyen rutas, notas y resultados. Se borran al cerrar normalmente.|Le copie includono percorsi, note e risultati. Vengono eliminate alla chiusura normale.
Overview screening. Verify at native zoom.|Esmane ülevaade. Kontrolli algses suuruses.|Обзорная проверка. Уточните при исходном масштабе.|საწყისი მიმოხილვა. გადაამოწმეთ საწყის მასშტაბზე.|Übersicht. In Originalgröße prüfen.|Aperçu. Vérifiez à la résolution native.|Vista general. Comprueba a resolución original.|Panoramica. Verifica alla risoluzione originale.
PDF report|PDF-aruanne|Отчёт PDF|PDF ანგარიში|PDF-Bericht|Rapport PDF|Informe PDF|Rapporto PDF
Review points|Kontrolli punkte|Проверить точки|წერტილების შემოწმება|Punkte prüfen|Vérifier les points|Revisar puntos|Verifica punti
Sample size|Proovi mõõtmed|Размер выборки|ნიმუშის ზომა|Bildgröße|Taille de l’échantillon|Tamaño de muestra|Dimensioni campione
Select local models|Vali kohalikud mudelid|Выберите модели|აირჩიეთ ლოკალური მოდელები|Lokale Modelle wählen|Choisir les modèles locaux|Elegir modelos locales|Scegli modelli locali
Choose a new workspace name.|Vali tööruumile uus nimi.|Выберите новое имя рабочей области.|აირჩიეთ სამუშაო სივრცის ახალი სახელი.|Neuen Namen für den Arbeitsbereich wählen.|Choisissez un nouveau nom d’espace.|Elige otro nombre para el espacio.|Scegli un nuovo nome per l’area di lavoro.
Prediction|Ennustus|Прогноз|პროგნოზი|Vorhersage|Prédiction|Predicción|Previsione
Pixels|Pikslid|Пиксели|პიქსელები|Pixel|Pixels|Píxeles|Pixel
Classification|Liigitus|Классификация|კლასიფიკაცია|Klassifikation|Classification|Clasificación|Classificazione
Detection method|Tuvastusmeetod|Метод обнаружения|აღმოჩენის მეთოდი|Erkennungsmethode|Méthode de détection|Método de detección|Metodo di rilevamento
Import|Impordi|Импорт|იმპორტი|Importieren|Importer|Importar|Importa
New protocol|Uus protokoll|Новый протокол|ახალი პროტოკოლი|Neues Protokoll|Nouveau protocole|Nuevo protocolo|Nuovo protocollo
Save protocol|Salvesta protokoll|Сохранить протокол|პროტოკოლის შენახვა|Protokoll speichern|Enregistrer le protocole|Guardar protocolo|Salva protocollo
Protocol name|Protokolli nimi|Название протокола|პროტოკოლის სახელი|Protokollname|Nom du protocole|Nombre del protocolo|Nome protocollo
Replace saved protocol?|Kas asendada salvestatud protokoll?|Заменить сохранённый протокол?|შევცვალოთ შენახული პროტოკოლი?|Gespeichertes Protokoll ersetzen?|Remplacer le protocole enregistré ?|¿Sustituir el protocolo guardado?|Sostituire il protocollo salvato?
Cells, glands, vessels…|Rakud, näärmed, veresooned…|Клетки, железы, сосуды…|უჯრედები, ჯირკვლები, სისხლძარღვები…|Zellen, Drüsen, Gefäße…|Cellules, glandes, vaisseaux…|Células, glándulas, vasos…|Cellule, ghiandole, vasi…
Target|Sihtobjekt|Объект|სამიზნე|Zielobjekt|Cible|Objetivo|Bersaglio
Objects|Objektid|Объекты|ობიექტები|Objekte|Objets|Objetos|Oggetti
Threshold|Lävi|Порог|ზღვარი|Schwellenwert|Seuil|Umbral|Soglia
Image channel|Pildikanal|Канал изображения|სურათის არხი|Bildkanal|Canal d’image|Canal de imagen|Canale immagine
Latest points|Viimased punktid|Последние точки|ბოლო წერტილები|Letzte Punkte|Derniers points|Últimos puntos|Ultimi punti
Point layer|Punktikiht|Слой точек|წერტილების ფენა|Punktebene|Calque de points|Capa de puntos|Livello punti
Reference layer|Võrdluskiht|Опорный слой|საცნობარო ფენა|Referenzebene|Calque de référence|Capa de referencia|Livello di riferimento
Same population|Sama populatsioon|Та же популяция|იგივე პოპულაცია|Gleiche Population|Même population|Misma población|Stessa popolazione
Sample edge (px)|Proovi külg (px)|Сторона выборки (px)|ნიმუშის გვერდი (px)|Bildkante (px)|Côté de l’échantillon (px)|Lado de muestra (px)|Lato campione (px)
Min. size (sample px)|Min suurus (proovi px)|Мин. размер (px выборки)|მინ. ზომა (ნიმუშის px)|Min. Größe (Bild-px)|Taille min. (px échantillon)|Tamaño mín. (px muestra)|Dim. min. (px campione)
Radius (µm / px)|Raadius (µm / px)|Радиус (µm / px)|რადიუსი (µm / px)|Radius (µm / px)|Rayon (µm / px)|Radio (µm / px)|Raggio (µm / px)
Output|Väljund|Вывод|გამოტანა|Ausgabe|Sortie|Salida|Uscita
Run analysis|Käivita analüüs|Запустить анализ|ანალიზის გაშვება|Analyse starten|Lancer l’analyse|Iniciar análisis|Avvia analisi
Run preview|Eelvaade|Предпросмотр|წინასწარი ნახვა|Vorschau|Aperçu|Vista previa|Anteprima
Runs|Käivitused|Запуски|გაშვებები|Durchläufe|Exécutions|Ejecuciones|Esecuzioni
Errors|Vead|Ошибки|შეცდომები|Fehler|Erreurs|Errores|Errori
Finished|Valmis|Завершено|დასრულდა|Abgeschlossen|Terminé|Finalizado|Completato
Stopped|Peatatud|Остановлено|შეჩერდა|Angehalten|Arrêté|Detenido|Interrotto
Review errors|Kontrolli vigu|Проверить ошибки|შეცდომების შემოწმება|Fehler prüfen|Vérifier les erreurs|Revisar errores|Verifica errori
Retry unfinished|Jätka pooleliolevaid|Повторить незавершённые|დაუსრულებლის გამეორება|Offene erneut starten|Relancer les tâches en attente|Reintentar pendientes|Riprova incompleti
Stop after field|Peata pärast välja|Остановить после поля|გაჩერება ველის შემდეგ|Nach Feld anhalten|Arrêter après ce champ|Parar tras este campo|Ferma dopo il campo
Colour threshold|Värvilävi|Цветовой порог|ფერის ზღვარი|Farbschwelle|Seuil de couleur|Umbral de color|Soglia di colore
Automatic segmentation|Automaatne jaotus|Автосегментация|ავტოსეგმენტაცია|Autosegmentierung|Segmentation auto|Segmentación auto|Segmentazione auto
Slide quality|Preparaadi kvaliteet|Качество слайда|სლაიდის ხარისხი|Bildqualität|Qualité de lame|Calidad de lámina|Qualità vetrino
Spatial analysis|Ruumianalüüs|Анализ расстояний|სივრცითი ანალიზი|Raumanalyse|Analyse spatiale|Análisis espacial|Analisi spaziale
Manual points|Käsitsi punktid|Точки вручную|ხელით დასმა|Manuelle Punkte|Points manuels|Puntos manuales|Punti manuali
Local models|Kohalikud mudelid|Локальные модели|ადგილობრივი მოდელები|Lokale Modelle|Modèles locaux|Modelos locales|Modelli locali
All regions on slide|Preparaadi kõik piirkonnad|Все области слайда|სლაიდის ყველა უბანი|Alle Regionen des Schnitts|Toutes les régions de la lame|Todas las regiones de la lámina|Tutte le regioni del vetrino
Tissue compartment|Koekompartiment|Компонент ткани|ქსოვილის კომპონენტი|Gewebekompartiment|Compartiment tissulaire|Compartimento tisular|Compartimento tissutale
Same case|Sama juhtum|Тот же случай|იგივე შემთხვევა|Gleicher Fall|Même cas|Mismo caso|Stesso caso
All regions|Kõik piirkonnad|Все области|ყველა უბანი|Alle Regionen|Toutes les régions|Todas las regiones|Tutte le regioni
Whole slides|Terved preparaadid|Слайды целиком|სრული სლაიდები|Ganze Schnitte|Lames entières|Láminas completas|Vetrini interi
Study draft|Uuringu mustand|Черновик исследования|კვლევის მონახაზი|Studienentwurf|Brouillon d’étude|Borrador de estudio|Bozza di studio
Dark pixels|Tumedad pikslid|Тёмные пиксели|მუქი პიქსელები|Dunkle Pixel|Pixels sombres|Píxeles oscuros|Pixel scuri
Bright pixels|Heledad pikslid|Светлые пиксели|ღია პიქსელები|Helle Pixel|Pixels clairs|Píxeles claros|Pixel chiari
Saturation|Küllastus|Насыщенность|გაჯერება|Sättigung|Saturation|Saturación|Saturazione
Red|Punane|Красный|წითელი|Rot|Rouge|Rojo|Rosso
Green|Roheline|Зелёный|მწვანე|Grün|Vert|Verde|Verde
Blue|Sinine|Синий|ლურჯი|Blau|Bleu|Azul|Blu
Brown contrast|Pruuni kontrast|Контраст коричневого|ყავისფრის კონტრასტი|Braunkontrast|Contraste du brun|Contraste marrón|Contrasto marrone
Count|Arv|Количество|რაოდენობა|Anzahl|Nombre|Recuento|Conteggio
Density|Tihedus|Плотность|სიმკვრივე|Dichte|Densité|Densidad|Densità
Intensity|Intensiivsus|Интенсивность|ინტენსივობა|Intensität|Intensité|Intensidad|Intensità
Distance|Kaugus|Расстояние|მანძილი|Abstand|Distance|Distancia|Distanza
Object segmentation|Objektide segmentimine|Сегментация объектов|ობიექტების სეგმენტაცია|Objektsegmentierung|Segmentation des objets|Segmentación de objetos|Segmentazione oggetti
Colour measurement|Värvi mõõtmine|Измерение цвета|ფერის გაზომვა|Farbmessung|Mesure de couleur|Medición de color|Misura del colore
Quality review|Kvaliteedikontroll|Проверка качества|ხარისხის შემოწმება|Qualitätsprüfung|Contrôle qualité|Control de calidad|Controllo qualità
Point density|Punktitihedus|Плотность точек|წერტილების სიმკვრივე|Punktdichte|Densité de points|Densidad de puntos|Densità punti
Neighbour distances|Naabrite kaugused|Расстояния до соседей|მეზობლების მანძილები|Nachbarabstände|Distances aux voisins|Distancias a vecinos|Distanze dai vicini
Model comparison|Mudelite võrdlus|Сравнение моделей|მოდელების შედარება|Modellvergleich|Comparaison de modèles|Comparación de modelos|Confronto modelli
Region area|Piirkonna pindala|Площадь области|უბნის ფართობი|Regionsfläche|Surface de la région|Área de la región|Area della regione
Nuclear staining|Tuumade värving|Окраска ядер|ბირთვების შეღებვა|Kernfärbung|Marquage nucléaire|Tinción nuclear|Colorazione nucleare
Overlay|Ülekattekiht|Наложение|ზედა ფენა|Überlagerung|Superposition|Superposición|Sovrapposizione
Heatmap|Soojuskaart|Тепловая карта|სითბური რუკა|Heatmap|Carte thermique|Mapa de calor|Mappa di calore
Table|Tabel|Таблица|ცხრილი|Tabelle|Tableau|Tabla|Tabella
Report|Aruanne|Отчёт|ანგარიში|Bericht|Rapport|Informe|Rapporto
Reviewed tiles|Vaadatud paanid|Проверено фрагментов|შემოწმებული ფრაგმენტები|Geprüfte Kacheln|Tuiles examinées|Teselas revisadas|Riquadri verificati
Flagged tiles|Märgitud paanid|Отмечено фрагментов|მონიშნული ფრაგმენტები|Markierte Kacheln|Tuiles signalées|Teselas marcadas|Riquadri segnalati
Tissue estimate|Koe hinnanguline osakaal|Оценка доли ткани|ქსოვილის სავარაუდო წილი|Geschätzter Gewebeanteil|Part estimée de tissu|Proporción estimada de tejido|Quota stimata di tessuto
Area fraction|Pindala osakaal|Доля площади|ფართობის წილი|Flächenanteil|Fraction de surface|Fracción de área|Frazione di area
Mean channel|Kanali keskmine|Среднее по каналу|არხის საშუალო|Kanalmittelwert|Moyenne du canal|Media del canal|Media canale
Mean nearest|Keskmine lähim kaugus|Среднее до соседа|უახლოესი მანძილის საშუალო|Mittlerer Nachbarabstand|Distance moyenne au voisin|Distancia media al vecino|Distanza media dal vicino
Median nearest|Lähima kauguse mediaan|Медиана до соседа|უახლოესი მანძილის მედიანა|Medianer Nachbarabstand|Distance médiane au voisin|Distancia mediana al vecino|Distanza mediana dal vicino
Within radius|Raadiuse piires|В пределах радиуса|რადიუსში|Im Radius|Dans le rayon|Dentro del radio|Entro il raggio
Near boundary|Piiri lähedal|У границы|საზღვართან|Randnah|Près du bord|Cerca del borde|Vicino al bordo
Mean edge distance|Keskmine kaugus servast|Среднее до границы|საშუალო მანძილი კიდემდე|Mittlerer Randabstand|Distance moyenne au bord|Distancia media al borde|Distanza media dal bordo
Peak bin|Suurim arv ruudus|Максимум в ячейке|მაქსიმუმი უჯრაში|Maximum je Rasterfeld|Maximum par case|Máximo por celda|Massimo per cella
Low detail|Vähe detaile|Низкая детализация|დეტალების ნაკლებობა|Wenig Details|Peu de détails|Poco detalle|Pochi dettagli
Dense areas|Tihedad alad|Плотные участки|მკვრივი უბნები|Dichte Bereiche|Zones denses|Áreas densas|Aree dense
Bright voids|Heledad tühimikud|Светлые пустоты|ღია სიცარიელეები|Helle Lücken|Vides clairs|Huecos claros|Vuoti chiari
Colour outliers|Värvierindid|Отклонения цвета|ფერის გადახრები|Farbabweichungen|Écarts de couleur|Colores atípicos|Colori anomali
Empty|Tühi|Пустые|ცარიელი|Leer|Vides|Vacías|Vuoti
Optional upper bounds for mean channel intensity, from 0 to 255.|Kanali keskmise intensiivsuse valikulised ülempiirid vahemikus 0–255.|Необязательные верхние границы средней интенсивности канала от 0 до 255.|არხის საშუალო ინტენსივობის ზედა ზღვრები, 0-დან 255-მდე. შევსება არასავალდებულოა.|Optionale Obergrenzen der mittleren Kanalintensität von 0 bis 255.|Limites supérieures facultatives de l’intensité moyenne du canal, de 0 à 255.|Límites superiores opcionales de intensidad media del canal, de 0 a 255.|Limiti superiori facoltativi per l’intensità media del canale, da 0 a 255.
Use saved points from the same region. Distances use µm if calibrated and pixels otherwise.|Kasuta sama piirkonna salvestatud punkte. Kalibreeritud kaugused on mikromeetrites, muud pikslites.|Используйте точки из той же области. После калибровки расстояния указаны в мкм, без неё в пикселях.|გამოიყენეთ იმავე უბნის შენახული წერტილები. კალიბრაციისას მანძილი მოცემულია მიკრომეტრებში, სხვა შემთხვევაში პიქსელებში.|Gespeicherte Punkte derselben Region verwenden. Abstand mit Kalibrierung in µm, sonst in Pixeln.|Utilisez les points enregistrés dans la même région. Distances en µm après étalonnage, sinon en pixels.|Usa puntos guardados en la misma región. Las distancias se expresan en µm si hay calibración y en píxeles en caso contrario.|Usa punti salvati nella stessa regione. Distanze in µm con calibrazione, altrimenti in pixel.
Review low detail, bright voids, colour outliers, dense areas and empty tiles. Flags require visual confirmation.|Kontrolli väheseid detaile, heledaid tühimikke, värvierindeid, tihedaid alasid ja tühje paane. Kinnita märgistused visuaalselt.|Проверьте низкую детализацию, светлые пустоты, отклонения цвета, плотные участки и пустые фрагменты. Подтвердите отметки визуально.|შეამოწმეთ დეტალების ნაკლებობა, ღია სიცარიელეები, ფერის გადახრები, მკვრივი უბნები და ცარიელი ფრაგმენტები. ნიშნებს სჭირდება ვიზუალური დადასტურება.|Detailarme Stellen, helle Lücken, Farbabweichungen, dichte Bereiche und leere Kacheln prüfen. Markierungen visuell bestätigen.|Vérifiez les zones peu détaillées ou denses, vides clairs, écarts de couleur et tuiles vides. Confirmez visuellement les signalements.|Revisa la falta de detalle, los huecos claros, colores atípicos, áreas densas y teselas vacías. Confirma visualmente las marcas.|Controlla dettagli scarsi, vuoti chiari, colori anomali, aree dense e riquadri vuoti. Conferma visivamente le segnalazioni.
A saved model is missing. Attach the original weights.|Salvestatud mudel puudub. Lisa algsed kaalud.|Нет сохранённой модели. Подключите исходные веса.|შენახული მოდელი აკლია. დაურთეთ საწყისი წონები.|Gespeichertes Modell fehlt. Ursprüngliche Gewichte hinzufügen.|Modèle enregistré manquant. Joignez les poids d’origine.|Falta un modelo guardado. Adjunta los pesos originales.|Modello salvato mancante. Allega i pesi originali.
Maximum 4 MP per field.|Kuni 4 MP välja kohta.|До 4 Мп на поле.|მაქსიმუმ 4 მეგაპიქსელი ერთ ველზე.|Maximal 4 MP pro Feld.|4 Mpx maximum par champ.|Máximo 4 MP por campo.|Massimo 4 MP per campo.
Preview limits apply per model. Missing inputs are recorded as errors.|Eelvaate piirangud kehtivad iga mudeli kohta. Puuduvad sisendid märgitakse vigadena.|Ограничения предпросмотра действуют для каждой модели. Нехватка данных отмечается как ошибка.|წინასწარი ნახვის ზღვარი მოქმედებს თითოეულ მოდელზე. გამოტოვებული მონაცემები შეცდომად აღირიცხება.|Vorschaugrenzen gelten pro Modell. Fehlende Eingaben werden als Fehler erfasst.|Limites d’aperçu par modèle. Les données manquantes sont consignées comme erreurs.|Los límites de vista previa se aplican por modelo. Las entradas ausentes se registran como errores.|Limiti di anteprima per modello. I dati mancanti vengono registrati come errori.
Sampled image. Object sizes depend on resolution.|Valimipilt. Objektide suurus sõltub eraldusvõimest.|Выборка изображения. Размер объектов зависит от разрешения.|სურათის ნიმუში. ობიექტების ზომა გარჩევადობაზეა დამოკიდებული.|Stichprobenbild. Objektgrößen hängen von der Auflösung ab.|Image échantillonnée. La taille des objets dépend de la résolution.|Imagen muestreada. El tamaño de los objetos depende de la resolución.|Immagine campionata. Le dimensioni degli oggetti dipendono dalla risoluzione.
Split this run into batches of up to 512 fields and models.|Jaga töö kuni 512 välja ja mudeli kombinatsiooniga partiideks.|Разделите задание на пакеты до 512 сочетаний поля и модели.|დაყავით დავალება ჯგუფებად, თითოეულში ველისა და მოდელის მაქსიმუმ 512 წყვილით.|In Stapel mit bis zu 512 Feld-Modell-Paaren teilen.|Répartissez en lots de 512 paires champ-modèle au maximum.|Divide la ejecución en lotes de hasta 512 pares de campo y modelo.|Dividi il lavoro in lotti di massimo 512 coppie campo e modello.
No matching fields. Select a region or change scope.|Sobivaid välju pole. Vali piirkond või muuda ulatust.|Подходящих полей нет. Выберите область или измените охват.|შესაბამისი ველი ვერ მოიძებნა. აირჩიეთ უბანი ან შეცვალეთ მოცულობა.|Keine passenden Felder. Region wählen oder Umfang ändern.|Aucun champ correspondant. Choisissez une région ou changez la portée.|Sin campos coincidentes. Elige una región o cambia el alcance.|Nessun campo corrispondente. Scegli una regione o modifica l’ambito.
Choose a model from the local library.|Vali mudel kohalikust kogust.|Выберите модель из локальной библиотеки.|აირჩიეთ მოდელი ადგილობრივი ბიბლიოთეკიდან.|Modell aus der lokalen Bibliothek wählen.|Choisissez un modèle dans la bibliothèque locale.|Elige un modelo de la biblioteca local.|Scegli un modello dalla libreria locale.
Reader sets|Hindamiskomplektid|Наборы для оценки|შემფასებლის პაკეტები|Bewertungspakete|Dossiers de lecture|Paquetes de lectura|Pacchetti di lettura
Open reader set|Ava hindamiskomplekt|Открыть набор для оценки|შეფასების პაკეტის გახსნა|Bewertungspaket öffnen|Ouvrir un dossier de lecture|Abrir paquete de lectura|Apri pacchetto di lettura
Export reader set|Ekspordi hindamiskomplekt|Экспорт набора для оценки|შეფასების პაკეტის ექსპორტი|Bewertungspaket exportieren|Exporter le dossier de lecture|Exportar paquete de lectura|Esporta pacchetto di lettura
Import readings|Impordi hinnangud|Импорт оценок|შეფასებების იმპორტი|Bewertungen importieren|Importer les lectures|Importar lecturas|Importa letture
Reader code|Hindaja kood|Код эксперта|შემფასებლის კოდი|Prüfercode|Code du lecteur|Código de lector|Codice lettore
Response|Vastus|Ответ|პასუხი|Antwort|Réponse|Respuesta|Risposta
Submit readings|Kinnita hinnangud|Сдать оценки|შეფასებების ჩაბარება|Bewertungen abgeben|Valider les lectures|Entregar lecturas|Consegna letture
Previous|Eelmine|Назад|წინა|Zurück|Précédent|Anterior|Indietro
Next|Järgmine|Далее|შემდეგი|Weiter|Suivant|Siguiente|Avanti
Save responses|Salvesta vastused|Сохранить ответы|პასუხების შენახვა|Antworten speichern|Enregistrer les réponses|Guardar respuestas|Salva risposte
Enter an answer for every field.|Sisesta vastus iga välja kohta.|Введите ответ для каждого поля.|შეიყვანეთ პასუხი თითოეული ველისთვის.|Für jedes Feld eine Antwort eingeben.|Saisissez une réponse pour chaque champ.|Introduce una respuesta para cada campo.|Inserisci una risposta per ogni campo.
This package contains tissue images and the study question. Check for identifiers before sharing.|Pakett sisaldab koepilte ja uurimisküsimust. Enne jagamist kontrolli, et see ei sisaldaks isikut tuvastavaid andmeid.|Пакет содержит изображения ткани и вопрос исследования. Перед передачей проверьте наличие идентифицирующих данных.|პაკეტი შეიცავს ქსოვილის სურათებსა და საკვლევ კითხვას. გაზიარებამდე შეამოწმეთ, ხომ არ შეიცავს საიდენტიფიკაციო მონაცემებს.|Dieses Paket enthält Gewebebilder und die Forschungsfrage. Vor der Weitergabe auf identifizierende Angaben prüfen.|Ce dossier contient des images de tissus et la question de recherche. Vérifiez la présence d’identifiants avant de le partager.|El paquete contiene imágenes de tejido y la pregunta del estudio. Revisa si hay identificadores antes de compartirlo.|Il pacchetto contiene immagini di tessuto e il quesito di ricerca. Prima di condividerlo, verifica la presenza di identificativi.
Edit mask|Muuda maski|Правка маски|ნიღბის შეცვლა|Maske bearbeiten|Modifier le masque|Editar máscara|Modifica maschera
Class limits|Klassipiirid|Границы классов|კლასების ზღვრები|Klassengrenzen|Limites de classes|Límites de clase|Limiti classi
Add class|Lisa klass|Добавить класс|კლასის დამატება|Klasse hinzufügen|Ajouter une classe|Añadir clase|Aggiungi classe
Class name|Klassi nimi|Название класса|კლასის სახელი|Klassenname|Nom de classe|Nombre de clase|Nome classe
Upper limit|Ülempiir|Верхняя граница|ზედა ზღვარი|Obergrenze|Limite supérieure|Límite superior|Limite superiore
Add variable|Lisa muutuja|Добавить переменную|ცვლადის დამატება|Variable hinzufügen|Ajouter une variable|Añadir variable|Aggiungi variabile
Variables|Muutujad|Переменные|ცვლადები|Variablen|Variables|Variables|Variabili
Batch report|Partii aruanne|Сводный отчёт|ჯგუფის ანგარიში|Stapelbericht|Rapport de lot|Informe de lote|Rapporto del lotto
Reported results|Aruande tulemused|Результаты отчёта|ანგარიშის შედეგები|Berichtsergebnisse|Résultats du rapport|Resultados informados|Risultati riportati
Model tiles|Mudeli paanid|Фрагменты модели|მოდელის ფრაგმენტები|Modellkacheln|Tuiles du modèle|Teselas del modelo|Riquadri del modello
Readings imported|Hinnangud imporditud|Оценки импортированы|შეფასებები იმპორტირებულია|Bewertungen importiert|Lectures importées|Lecturas importadas|Letture importate
Use a different code for each independent reader.|Kasuta iga sõltumatu hindaja jaoks erinevat koodi.|Используйте отдельный код для каждого независимого эксперта.|თითოეულ დამოუკიდებელ შემფასებელს მიანიჭეთ განსხვავებული კოდი.|Für jeden unabhängigen Prüfer einen eigenen Code verwenden.|Utilisez un code différent pour chaque lecteur indépendant.|Usa un código distinto para cada lector independiente.|Usa un codice diverso per ciascun lettore indipendente.
Open report|Ava aruanne|Открыть отчёт|ანგარიშის გახსნა|Bericht öffnen|Ouvrir le rapport|Abrir informe|Apri rapporto
Workspace|Tööruum|Рабочая область|სამუშაო სივრცე|Arbeitsbereich|Espace de travail|Espacio de trabajo|Area di lavoro
Studies|Uuringud|Исследования|კვლევები|Studien|Études|Estudios|Studi
Activity|Tegevus|Журнал|აქტივობა|Aktivität|Activité|Actividad|Attività
Save|Salvesta|Сохранить|შენახვა|Speichern|Enregistrer|Guardar|Salva
Save as…|Salvesta kui…|Сохранить как…|შენახვა როგორც…|Speichern unter…|Enregistrer sous…|Guardar como…|Salva con nome…
Open workspace…|Ava tööruum…|Открыть рабочую область…|სამუშაო სივრცის გახსნა…|Arbeitsbereich öffnen…|Ouvrir un espace…|Abrir espacio de trabajo…|Apri area di lavoro…
New workspace|Uus tööruum|Новая рабочая область|ახალი სამუშაო სივრცე|Neuer Arbeitsbereich|Nouvel espace|Nuevo espacio de trabajo|Nuova area di lavoro
Untitled workspace|Nimetu tööruum|Без названия|უსათაურო სივრცე|Unbenannter Bereich|Espace sans titre|Espacio sin título|Area senza titolo
Local only|Ainult kohalik|Локально|ლოკალურად|Nur lokal|En local|Solo local|Solo locale
Research use only|Ainult teadustööks|Только для исследований|მხოლოდ კვლევისთვის|Nur für Forschung|Recherche uniquement|Solo para investigación|Solo per ricerca
Slides|Preparaadid|Слайды|სლაიდები|Objektträger|Lames|Láminas|Vetrini
Add slides|Lisa preparaate|Добавить слайды|სლაიდების დამატება|Objektträger hinzufügen|Ajouter des lames|Añadir láminas|Aggiungi vetrini
Find a slide|Otsi preparaati|Найти слайд|სლაიდის ძებნა|Objektträger suchen|Chercher une lame|Buscar lámina|Cerca vetrino
Regions|Piirkonnad|Области|უბნები|Regionen|Régions|Regiones|Regioni
Draw region|Joonista piirkond|Выделить область|უბნის მონიშვნა|Region zeichnen|Tracer une région|Trazar región|Disegna regione
Pan|Nihuta|Сдвиг|გადაადგილება|Verschieben|Déplacer|Desplazar|Sposta
Fit|Mahuta|Вписать|მორგება|Einpassen|Ajuster|Ajustar|Adatta
Whole slide|Kogu preparaat|Весь слайд|მთელი სლაიდი|Ganzer Objektträger|Lame entière|Lámina completa|Intero vetrino
Select a slide|Vali preparaat|Выберите слайд|აირჩიეთ სლაიდი|Objektträger wählen|Choisir une lame|Elegir una lámina|Scegli un vetrino
Drop slides here|Lohista preparaadid siia|Перетащите слайды сюда|გადმოიტანეთ სლაიდები აქ|Objektträger hier ablegen|Déposez des lames ici|Suelta las láminas aquí|Trascina qui i vetrini
or open a saved workspace|või ava salvestatud tööruum|или откройте рабочую область|ან გახსენით შენახული სივრცე|oder gespeicherten Arbeitsbereich öffnen|ou ouvrez un espace enregistré|o abre un espacio guardado|o apri un’area salvata
Draw a region to begin.|Alustuseks joonista piirkond.|Сначала выделите область.|ჯერ მონიშნეთ უბანი.|Zuerst eine Region zeichnen.|Tracez une région pour commencer.|Traza una región para empezar.|Disegna una regione per iniziare.
No regions yet|Piirkondi veel pole|Областей пока нет|უბნები ჯერ არ არის|Noch keine Regionen|Aucune région|Aún no hay regiones|Nessuna regione
Rename|Nimeta ümber|Переименовать|გადარქმევა|Umbenennen|Renommer|Cambiar nombre|Rinomina
Remove|Eemalda|Убрать|ამოღება|Entfernen|Retirer|Quitar|Rimuovi
Case|Juhtum|Случай|შემთხვევა|Fall|Cas|Caso|Caso
Assign case|Seo juhtumiga|Связать со случаем|შემთხვევასთან მიბმა|Fall zuordnen|Associer à un cas|Asignar caso|Assegna caso
Calibration|Kalibreerimine|Калибровка|კალიბრაცია|Kalibrierung|Étalonnage|Calibración|Calibrazione
Slide details|Preparaadi andmed|Данные слайда|სლაიდის მონაცემები|Objektträgerdetails|Détails de la lame|Datos de la lámina|Dettagli vetrino
Dimensions|Mõõtmed|Размеры|ზომები|Abmessungen|Dimensions|Dimensiones|Dimensioni
Pixel size|Piksli suurus|Размер пикселя|პიქსელის ზომა|Pixelgröße|Taille de pixel|Tamaño de píxel|Dimensione pixel
Uncalibrated|Kalibreerimata|Без калибровки|უკალიბრაციო|Unkalibriert|Sans étalonnage|Sin calibrar|Senza calibrazione
Method|Meetod|Метод|მეთოდი|Methode|Méthode|Método|Metodo
Geometry|Geomeetria|Геометрия|გეომეტრია|Geometrie|Géométrie|Geometría|Geometria
Stain count|Värvunud rakud|Окрашенные клетки|შეღებილი უჯრედები|Gefärbte Zellen|Cellules marquées|Células teñidas|Cellule marcate
Local model|Kohalik mudel|Локальная модель|ლოკალური მოდელი|Lokales Modell|Modèle local|Modelo local|Modello locale
Area and dimensions|Pindala ja mõõtmed|Площадь и размеры|ფართობი და ზომები|Fläche und Maße|Surface et dimensions|Área y dimensiones|Area e dimensioni
Nuclear DAB staining|Tuumade DAB-värving|Окраска ядер DAB|ბირთვების DAB შეღებვა|DAB-Kernfärbung|Marquage nucléaire DAB|Tinción nuclear DAB|Colorazione nucleare DAB
ONNX detector|ONNX-detektor|Детектор ONNX|ONNX დეტექტორი|ONNX-Detektor|Détecteur ONNX|Detector ONNX|Rilevatore ONNX
Run on region|Käivita piirkonnas|Обработать область|უბნის დამუშავება|Region analysieren|Analyser la région|Analizar región|Analizza regione
Save measurement|Salvesta mõõtmine|Сохранить измерение|გაზომვის შენახვა|Messung speichern|Enregistrer la mesure|Guardar medición|Salva misura
Running…|Töötab…|Выполняется…|მუშავდება…|Läuft…|En cours…|En curso…|In corso…
Result|Tulemus|Результат|შედეგი|Ergebnis|Résultat|Resultado|Risultato
Show points|Kuva punktid|Показать точки|წერტილების ჩვენება|Punkte anzeigen|Afficher les points|Mostrar puntos|Mostra punti
Nuclei|Tuumad|Ядра|ბირთვები|Zellkerne|Noyaux|Núcleos|Nuclei
DAB positive|DAB-positiivsed|DAB-положительные|DAB-დადებითი|DAB-positiv|DAB positifs|DAB positivos|DAB positivi
Positive share|Positiivsete osakaal|Доля положительных|დადებითთა წილი|Positiver Anteil|Part positive|Fracción positiva|Quota positiva
H-score|H-skoor|H-score|H-ქულა|H-Score|H-score|H-score|H-score
Detections|Leitud objektid|Найдено объектов|ნაპოვნი ობიექტები|Erkannte Objekte|Détections|Detecciones|Rilevamenti
Classes|Klassid|Классы|კლასები|Klassen|Classes|Clases|Classi
Tiles|Pildipaanid|Фрагменты|ფრაგმენტები|Kacheln|Tuiles|Teselas|Riquadri
Area|Pindala|Площадь|ფართობი|Fläche|Surface|Área|Area
Width|Laius|Ширина|სიგანე|Breite|Largeur|Ancho|Larghezza
Height|Kõrgus|Высота|სიმაღლე|Höhe|Hauteur|Alto|Altezza
Details|Üksikasjad|Подробнее|დეტალები|Details|Détails|Detalles|Dettagli
Export|Ekspordi|Экспорт|ექსპორტი|Exportieren|Exporter|Exportar|Esporta
Export region|Ekspordi piirkond|Экспорт области|უბნის ექსპორტი|Region exportieren|Exporter la région|Exportar región|Esporta regione
Export results|Ekspordi tulemused|Экспорт результатов|შედეგების ექსპორტი|Ergebnisse exportieren|Exporter les résultats|Exportar resultados|Esporta risultati
Export draft|Ekspordi mustand|Экспорт черновика|მონახაზის ექსპორტი|Entwurf exportieren|Exporter le brouillon|Exportar borrador|Esporta bozza
Add to study|Lisa uuringusse|В исследование|კვლევაში დამატება|Zur Studie hinzufügen|Ajouter à l’étude|Añadir al estudio|Aggiungi allo studio
Study drafts|Uuringute mustandid|Черновики исследований|კვლევის მონახაზები|Studienentwürfe|Brouillons d’étude|Borradores de estudio|Bozze di studio
New study|Uus uuring|Новое исследование|ახალი კვლევა|Neue Studie|Nouvelle étude|Nuevo estudio|Nuovo studio
Study name|Uuringu nimi|Название исследования|კვლევის სახელი|Studienname|Nom de l’étude|Nombre del estudio|Nome dello studio
Research question|Uurimisküsimus|Вопрос исследования|საკვლევი კითხვა|Forschungsfrage|Question de recherche|Pregunta de investigación|Quesito di ricerca
No study drafts yet|Uuringute mustandeid veel pole|Черновиков пока нет|კვლევის მონახაზები ჯერ არ არის|Noch keine Studienentwürfe|Aucun brouillon d’étude|Aún no hay borradores|Nessuna bozza di studio
Add regions from the workspace to plan a study.|Uuringu kavandamiseks lisa tööruumist piirkondi.|Для планирования исследования добавьте выделенные участки из рабочей области.|კვლევის დასაგეგმად დაამატეთ უბნები სამუშაო სივრციდან.|Zur Studienplanung Regionen aus dem Arbeitsbereich hinzufügen.|Ajoutez des régions de l’espace de travail pour préparer une étude.|Añade regiones del espacio de trabajo para planificar un estudio.|Aggiungi regioni dall’area di lavoro per pianificare uno studio.
No results yet|Tulemusi veel pole|Результатов пока нет|შედეგები ჯერ არ არის|Noch keine Ergebnisse|Aucun résultat|Aún no hay resultados|Nessun risultato
Results appear here after you run a method.|Tulemused ilmuvad siia pärast meetodi käivitamist.|Здесь появятся результаты после запуска метода.|მეთოდის გაშვების შემდეგ შედეგები აქ გამოჩნდება.|Nach Ausführung der Methode erscheinen hier die Ergebnisse.|Les résultats s’affichent ici après l’exécution d’une méthode.|Los resultados aparecerán aquí al ejecutar un método.|I risultati appariranno qui dopo l’esecuzione di un metodo.
Open region|Ava piirkond|Открыть область|უბნის გახსნა|Region öffnen|Ouvrir la région|Abrir región|Apri regione
Open|Ava|Открыть|გახსნა|Öffnen|Ouvrir|Abrir|Apri
Cancel|Loobu|Отмена|გაუქმება|Abbrechen|Annuler|Cancelar|Annulla
Close|Sulge|Закрыть|დახურვა|Schließen|Fermer|Cerrar|Chiudi
Discard|Hülga|Отменить изменения|ცვლილებების გაუქმება|Verwerfen|Ignorer|Descartar|Scarta
Save changes?|Kas salvestada muudatused?|Сохранить изменения?|შევინახოთ ცვლილებები?|Änderungen speichern?|Enregistrer les modifications ?|¿Guardar cambios?|Salvare le modifiche?
Slide|Preparaat|Слайд|სლაიდი|Objektträger|Lame|Lámina|Vetrino
Region|Piirkond|Область|უბანი|Region|Région|Región|Regione
Time|Aeg|Время|დრო|Zeit|Heure|Hora|Ora
Name|Nimi|Название|სახელი|Name|Nom|Nombre|Nome
Language|Keel|Язык|ენა|Sprache|Langue|Idioma|Lingua
Choose a trusted model manifest|Vali usaldusväärse mudeli manifest|Выберите манифест доверенной модели|აირჩიეთ სანდო მოდელის მანიფესტი|Vertrauenswürdiges Modellmanifest wählen|Choisir le manifeste d’un modèle fiable|Elige un manifiesto de modelo de confianza|Scegli il manifesto di un modello attendibile
Only open workspaces and models you trust.|Ava ainult usaldusväärseid tööruume ja mudeleid.|Открывайте рабочие области и модели только из надёжных источников.|გახსენით მხოლოდ სანდო სამუშაო სივრცეები და მოდელები.|Nur vertrauenswürdige Arbeitsbereiche und Modelle öffnen.|Ouvrez uniquement des espaces et des modèles de confiance.|Abre solo espacios de trabajo y modelos de confianza.|Apri solo aree di lavoro e modelli attendibili.
Draft only. No images are sent.|Ainult mustand. Pilte ei saadeta.|Это черновик. Изображения не отправляются.|მხოლოდ მონახაზი. სურათები არ იგზავნება.|Nur Entwurf. Es werden keine Bilder gesendet.|Brouillon uniquement. Aucune image envoyée.|Solo borrador. No se envían imágenes.|Solo bozza. Nessuna immagine inviata.
Remove region?|Kas eemaldada piirkond?|Убрать область?|ამოვიღოთ უბანი?|Region entfernen?|Retirer la région ?|¿Quitar región?|Rimuovere la regione?
This region is used by a result or study.|See piirkond on seotud tulemuse või uuringuga.|Эта область связана с результатом или исследованием.|ეს უბანი დაკავშირებულია შედეგთან ან კვლევასთან.|Diese Region gehört zu einem Ergebnis oder einer Studie.|Cette région est liée à un résultat ou à une étude.|Esta región está vinculada a un resultado o estudio.|Questa regione è collegata a un risultato o a uno studio.
The slide has changed. Open the original file.|Preparaat on muutunud. Ava algne fail.|Слайд изменился. Откройте исходный файл.|სლაიდი შეიცვალა. გახსენით საწყისი ფაილი.|Der Objektträger wurde geändert. Originaldatei öffnen.|La lame a changé. Ouvrez le fichier d’origine.|La lámina ha cambiado. Abre el archivo original.|Il vetrino è cambiato. Apri il file originale.
Choose a smaller region.|Vali väiksem piirkond.|Выберите область поменьше.|აირჩიეთ უფრო მცირე უბანი.|Kleinere Region wählen.|Choisissez une région plus petite.|Elige una región más pequeña.|Scegli una regione più piccola.
Run history|Käivituste ajalugu|История запусков|გაშვების ისტორია|Ausführungsverlauf|Historique des analyses|Historial de análisis|Cronologia analisi
Clear selection|Tühista valik|Снять выделение|მონიშვნის მოხსნა|Auswahl aufheben|Désélectionner|Quitar selección|Deseleziona
Select a region|Vali piirkond|Выберите область|აირჩიეთ უბანი|Region wählen|Choisir une région|Elegir una región|Scegli una regione
Measurements|Mõõtmised|Измерения|გაზომვები|Messungen|Mesures|Mediciones|Misure
Slide files|Preparaadifailid|Файлы слайдов|სლაიდის ფაილები|Objektträgerdateien|Fichiers de lames|Archivos de láminas|File dei vetrini
Change method|Muuda meetodit|Сменить метод|მეთოდის შეცვლა|Methode wechseln|Changer de méthode|Cambiar método|Cambia metodo
Start with a slide|Alusta preparaadist|Начните со слайда|დაიწყეთ სლაიდით|Mit einem Objektträger beginnen|Commencez par une lame|Empieza con una lámina|Inizia da un vetrino
New region|Uus piirkond|Новая область|ახალი უბანი|Neue Region|Nouvelle région|Nueva región|Nuova regione
Source|Allikas|Источник|წყარო|Quelle|Source|Origen|Origine
Model|Mudel|Модель|მოდელი|Modell|Modèle|Modelo|Modello
Export image|Ekspordi pilt|Экспорт изображения|სურათის ექსპორტი|Bild exportieren|Exporter l’image|Exportar imagen|Esporta immagine
Saved|Salvestatud|Сохранено|შენახულია|Gespeichert|Enregistré|Guardado|Salvato
Notes|Märkmed|Заметки|შენიშვნები|Notizen|Notes|Notas|Note
Back to workspace|Tagasi tööruumi|В рабочую область|სამუშაო სივრცეში დაბრუნება|Zurück zum Arbeitsbereich|Retour à l’espace de travail|Volver al espacio de trabajo|Torna all’area di lavoro
Choose a study|Vali uuring|Выберите исследование|აირჩიეთ კვლევა|Studie wählen|Choisir une étude|Elegir un estudio|Scegli uno studio
Add|Lisa|Добавить|დამატება|Hinzufügen|Ajouter|Añadir|Aggiungi
View|Vaata|Просмотр|ნახვა|Anzeigen|Afficher|Ver|Visualizza
Hide|Peida|Скрыть|დამალვა|Ausblenden|Masquer|Ocultar|Nascondi
Project|Projekt|Проект|პროექტი|Projekt|Projet|Proyecto|Progetto
Workspace files|Tööruumi failid|Файлы рабочей области|სამუშაო სივრცის ფაილები|Arbeitsbereichsdateien|Fichiers d’espace de travail|Archivos del espacio de trabajo|File dell’area di lavoro
Slide overview|Preparaadi ülevaade|Обзор слайда|სლაიდის მიმოხილვა|Übersicht|Aperçu de la lame|Vista de la lámina|Panoramica vetrino
Results|Tulemused|Результаты|შედეგები|Ergebnisse|Résultats|Resultados|Risultati
Study|Uuring|Исследование|კვლევა|Studie|Étude|Estudio|Studio
Selected region|Valitud piirkond|Выбранная область|არჩეული უბანი|Ausgewählte Region|Région sélectionnée|Región seleccionada|Regione selezionata
No matching slides|Sobivaid preparaate pole|Слайды не найдены|სლაიდები ვერ მოიძებნა|Keine passenden Objektträger|Aucune lame trouvée|No se encontraron láminas|Nessun vetrino trovato
Add another slide|Lisa veel üks preparaat|Добавить ещё слайд|სხვა სლაიდის დამატება|Weiteren Objektträger hinzufügen|Ajouter une autre lame|Añadir otra lámina|Aggiungi un altro vetrino
All cases|Kõik juhtumid|Все случаи|ყველა შემთხვევა|Alle Fälle|Tous les cas|Todos los casos|Tutti i casi
Add files|Lisa faile|Добавить файлы|ფაილების დამატება|Dateien hinzufügen|Ajouter des fichiers|Añadir archivos|Aggiungi file
Save workspace|Salvesta tööruum|Сохранить рабочую область|სამუშაო სივრცის შენახვა|Arbeitsbereich speichern|Enregistrer l’espace|Guardar espacio de trabajo|Salva area di lavoro
Edit name|Muuda nime|Изменить название|სახელის შეცვლა|Namen ändern|Modifier le nom|Editar nombre|Modifica nome
Delete|Kustuta|Удалить|წაშლა|Löschen|Supprimer|Eliminar|Elimina
Open slides|Ava preparaadid|Открыть слайды|სლაიდების გახსნა|Objektträger öffnen|Ouvrir des lames|Abrir láminas|Apri vetrini
Last result|Viimane tulemus|Последний результат|ბოლო შედეგი|Letztes Ergebnis|Dernier résultat|Último resultado|Ultimo risultato
Tools|Tööriistad|Инструменты|ხელსაწყოები|Werkzeuge|Outils|Herramientas|Strumenti
Choose a region or draw a new one.|Vali piirkond või joonista uus.|Выберите область или выделите новую.|აირჩიეთ უბანი ან მონიშნეთ ახალი.|Region wählen oder neu zeichnen.|Choisissez une région ou tracez-en une.|Elige una región o traza una nueva.|Scegli una regione o disegnane una nuova.
Open a workspace|Ava tööruum|Открыть рабочую область|სამუშაო სივრცის გახსნა|Arbeitsbereich öffnen|Ouvrir un espace de travail|Abrir espacio de trabajo|Apri un’area di lavoro
Double-click a result to return to the region.|Piirkonda naasmiseks tee tulemusel topeltklõps.|Дважды нажмите на результат, чтобы вернуться к области.|უბანზე დასაბრუნებლად ორჯერ დააწკაპუნეთ შედეგზე.|Doppelklick auf ein Ergebnis führt zurück zur Region.|Double-cliquez sur un résultat pour revenir à la région.|Haz doble clic en un resultado para volver a la región.|Fai doppio clic su un risultato per tornare alla regione.
Nothing is uploaded.|Midagi ei laadita üles.|Данные не отправляются.|მონაცემები არ იგზავნება.|Es wird nichts hochgeladen.|Aucun envoi de données.|No se sube ningún dato.|Nessun dato viene caricato.
Add a region to this draft|Lisa piirkond sellesse mustandisse|Добавить область в черновик|უბნის მონახაზში დამატება|Region zum Entwurf hinzufügen|Ajouter une région au brouillon|Añadir región a este borrador|Aggiungi regione alla bozza
Ready|Valmis|Готово|მზადაა|Bereit|Prêt|Listo|Pronto
Study plan|Uuringuplaan|План исследования|კვლევის გეგმა|Studienplan|Plan d’étude|Plan del estudio|Piano dello studio
Export regions|Ekspordi piirkonnad|Экспорт областей|უბნების ექსპორტი|Regionen exportieren|Exporter les régions|Exportar regiones|Esporta regioni
Manage slide|Halda preparaati|Управление слайдом|სლაიდის მართვა|Objektträger verwalten|Gérer la lame|Gestionar lámina|Gestisci vetrino
Workspaces store local file paths.|Tööruumid salvestavad kohalike failide asukohad.|Рабочие области хранят пути к локальным файлам.|სამუშაო სივრცე ინახავს ლოკალური ფაილების მისამართებს.|Arbeitsbereiche speichern lokale Dateipfade.|Les espaces conservent les chemins des fichiers locaux.|Los espacios guardan las rutas de archivos locales.|Le aree di lavoro memorizzano i percorsi dei file locali.
Finish the current run first.|Lõpeta esmalt praegune töö.|Сначала завершите текущую обработку.|ჯერ დაასრულეთ მიმდინარე პროცესი.|Zuerst laufende Analyse beenden.|Terminez d’abord l’analyse en cours.|Termina primero el análisis actual.|Termina prima l’analisi in corso.
Region name|Piirkonna nimi|Название области|უბნის სახელი|Regionsname|Nom de la région|Nombre de la región|Nome regione
Slide name|Preparaadi nimi|Название слайда|სლაიდის სახელი|Objektträgername|Nom de la lame|Nombre de la lámina|Nome vetrino
Remove slide?|Kas eemaldada preparaat?|Убрать слайд?|ამოვიღოთ სლაიდი?|Objektträger entfernen?|Retirer la lame ?|¿Quitar lámina?|Rimuovere il vetrino?
This slide is used by a result or study.|See preparaat on seotud tulemuse või uuringuga.|Этот слайд связан с результатом или исследованием.|ეს სლაიდი დაკავშირებულია შედეგთან ან კვლევასთან.|Dieser Objektträger gehört zu einem Ergebnis oder einer Studie.|Cette lame est liée à un résultat ou à une étude.|Esta lámina está vinculada a un resultado o estudio.|Questo vetrino è collegato a un risultato o a uno studio.
Review the slide calibration before measuring.|Enne mõõtmist kontrolli preparaadi kalibreeringut.|Перед измерением проверьте калибровку слайда.|გაზომვამდე შეამოწმეთ სლაიდის კალიბრაცია.|Vor der Messung die Kalibrierung prüfen.|Vérifiez l’étalonnage de la lame avant de mesurer.|Comprueba la calibración de la lámina antes de medir.|Verifica la calibrazione del vetrino prima di misurare.
Full resolution|Täiseraldusvõime|Полное разрешение|სრული გარჩევადობა|Volle Auflösung|Pleine résolution|Resolución completa|Risoluzione completa
Show regions|Kuva piirkonnad|Показать области|უბნების ჩვენება|Regionen anzeigen|Afficher les régions|Mostrar regiones|Mostra regioni
For DAB and haematoxylin slides only.|Ainult DAB-i ja hematoksüliiniga värvitud preparaatidele.|Только для препаратов с ДАБ и гематоксилином.|მხოლოდ DAB-ითა და ჰემატოქსილინით შეღებილი პრეპარატებისთვის.|Nur für DAB und Hämatoxylin.|Lames colorées au DAB et à l’hématoxyline uniquement.|Solo para portaobjetos teñidos con DAB y hematoxilina.|Solo per vetrini con DAB ed ematossilina.
Manual observation|Käsitsi vaatlus|Наблюдение|ხელით დაკვირვება|Manuelle Beobachtung|Observation manuelle|Observación manual|Osservazione manuale
Values, notes and points|Väärtused, märkmed ja punktid|Значения, заметки и точки|მნიშვნელობები, ჩანაწერები და წერტილები|Werte, Notizen und Punkte|Valeurs, notes et points|Valores, notas y puntos|Valori, note e punti
Record observation|Lisa vaatlus|Записать наблюдение|დაკვირვების ჩაწერა|Beobachtung erfassen|Saisir une observation|Registrar observación|Registra osservazione
Measurement name|Mõõtmise nimi|Название измерения|გაზომვის სახელი|Messgröße|Nom de la mesure|Nombre de la medida|Nome della misura
Value|Väärtus|Значение|მნიშვნელობა|Wert|Valeur|Valor|Valore
Unit|Ühik|Единица|ერთეული|Einheit|Unité|Unidad|Unità
Point count|Punktide arv|Число точек|წერტილების რაოდენობა|Punktzahl|Nombre de points|Número de puntos|Numero di punti
Undo last|Võta viimane tagasi|Отменить последнее|ბოლოს გაუქმება|Letzten Punkt entfernen|Annuler le dernier point|Deshacer el último|Annulla ultimo
Click inside the region to mark points. Drag to pan.|Punktide märkimiseks klõpsa piirkonnas. Vaate nihutamiseks lohista.|Щёлкните в области, чтобы отметить точку. Перетаскивайте для перемещения.|წერტილის აღსანიშნავად დააწკაპუნეთ უბნის შიგნით. გადასაადგილებლად გადაათრიეთ.|Zum Markieren in die Region klicken. Zum Verschieben ziehen.|Cliquez dans la région pour marquer des points. Faites glisser pour déplacer la vue.|Haz clic dentro de la región para marcar puntos. Arrastra para desplazarte.|Fai clic nella regione per segnare i punti. Trascina per spostare la vista.
Enter a value or leave it blank to use the point count.|Sisesta väärtus või jäta väli tühjaks, et kasutada punktide arvu.|Введите значение или оставьте поле пустым для подсчёта точек.|შეიყვანეთ მნიშვნელობა ან დატოვეთ ცარიელი წერტილების რაოდენობის გამოსაყენებლად.|Wert eingeben oder für die Anzahl der Punkte leer lassen.|Entrez une valeur ou laissez le champ vide pour compter les points.|Introduce un valor o déjalo vacío para usar el número de puntos.|Inserisci un valore o lascia vuoto per usare il conteggio dei punti.
Zoom in to mark points.|Punktide märkimiseks suurenda vaadet.|Увеличьте масштаб для разметки точек.|წერტილების მოსანიშნად გაადიდეთ.|Zum Markieren vergrößern.|Zoomez pour marquer des points.|Amplía para marcar puntos.|Ingrandisci per segnare i punti.
"""


_LABELS += """
Arrange panels|Paiguta paneele|Расположить панели|პანელების განლაგება|Bereiche anordnen|Organiser les panneaux|Organizar paneles|Disponi pannelli
System resources|Süsteemiressursid|Ресурсы системы|სისტემის რესურსები|Systemressourcen|Ressources système|Recursos del sistema|Risorse di sistema
Uncertainty map|Ebakindluse kaart|Карта неопределённости|გაურკვევლობის რუკა|Unsicherheitskarte|Carte d’incertitude|Mapa de incertidumbre|Mappa di incertezza
Groups of 2+|Vähemalt 2 punktiga rühmad|Группы из 2+ точек|2+ წერტილის ჯგუფები|Gruppen ab 2 Punkten|Groupes de 2 ou plus|Grupos de 2 o más|Gruppi di almeno 2
Isolated points|Eraldi punktid|Одиночные точки|ცალკეული წერტილები|Einzelpunkte|Points isolés|Puntos aislados|Punti isolati
Largest group|Suurim rühm|Макс. группа|უდიდესი ჯგუფი|Größte Gruppe|Plus grand groupe|Mayor grupo|Gruppo più grande
"""

_LABELS += """
Commands and navigation|Käsud ja navigeerimine|Команды и навигация|ბრძანებები და ნავიგაცია|Befehle und Navigation|Commandes et navigation|Comandos y navegación|Comandi e navigazione
Add bookmark|Lisa järjehoidja|Добавить закладку|სანიშნის დამატება|Lesezeichen hinzufügen|Ajouter un signet|Añadir marcador|Aggiungi segnalibro
Bookmarks|Järjehoidjad|Закладки|სანიშნები|Lesezeichen|Signets|Marcadores|Segnalibri
Remove bookmark?|Kas eemaldada järjehoidja?|Удалить закладку?|წაიშალოს სანიშნი?|Lesezeichen entfernen?|Supprimer le signet ?|¿Quitar el marcador?|Rimuovere il segnalibro?
Limit of 200 bookmarks per slide.|Ühel preparaadil võib olla kuni 200 järjehoidjat.|На одном стекле может быть до 200 закладок.|ერთ სლაიდზე შესაძლებელია 200-მდე სანიშნის დამატება.|Maximal 200 Lesezeichen pro Objektträger.|Limite de 200 signets par lame.|Máximo de 200 marcadores por portaobjetos.|Massimo 200 segnalibri per vetrino.
Find a command, slide, region, result or bookmark|Otsi käsku, preparaati, piirkonda, tulemust või järjehoidjat|Найти команду, слайд, область, результат или закладку|მოძებნეთ ბრძანება, სლაიდი, უბანი, შედეგი ან სანიშნი|Befehl, Objektträger, Region, Ergebnis oder Lesezeichen finden|Rechercher une commande, lame, région, un résultat ou signet|Buscar comando, lámina, región, resultado o marcador|Cerca comando, vetrino, regione, risultato o segnalibro
Cell gallery|Rakugalerii|Галерея клеток|უჯრედების გალერეა|Zellgalerie|Galerie de cellules|Galería celular|Galleria cellulare
Cells by structure|Rakud struktuuride kaupa|Клетки по структурам|უჯრედები სტრუქტურების მიხედვით|Zellen je Struktur|Cellules par structure|Células por estructura|Cellule per struttura
Tubule outlines|Torukeste piirjooned|Контуры канальцев|მილაკების კონტურები|Tubuluskonturen|Contours des tubes|Contornos de túbulos|Contorni dei tubuli
Layers|Kihid|Слои|შრეები|Ebenen|Calques|Capas|Livelli
Layer manager|Kihtide haldur|Управление слоями|შრეების მართვა|Ebenenverwaltung|Gestion des calques|Gestor de capas|Gestione livelli
Color|Värv|Цвет|ფერი|Farbe|Couleur|Color|Colore
Opacity|Läbipaistmatus|Непрозрачность|გაუმჭვირვალობა|Deckkraft|Opacité|Opacidad|Opacità
Add layer|Lisa kiht|Добавить слой|შრის დამატება|Ebene hinzufügen|Ajouter un calque|Añadir capa|Aggiungi livello
Remove layer|Eemalda kiht|Убрать слой|შრის ამოშლა|Ebene entfernen|Retirer le calque|Quitar capa|Rimuovi livello
Original colours|Algvärvid|Исходные цвета|საწყისი ფერები|Originalfarben|Couleurs d’origine|Colores originales|Colori originali
Move up|Liiguta üles|Выше|ზემოთ|Nach oben|Monter|Subir|Sposta su
Move down|Liiguta alla|Ниже|ქვემოთ|Nach unten|Descendre|Bajar|Sposta giù
Save layers|Salvesta kihid|Сохранить слои|შრეების შენახვა|Ebenen speichern|Enregistrer les calques|Guardar capas|Salva livelli
Export view|Ekspordi vaade|Экспорт вида|ხედის ექსპორტი|Ansicht exportieren|Exporter la vue|Exportar vista|Esporta vista
Open a result with cell detections first.|Ava esmalt rakuleidudega tulemus.|Сначала откройте результат с клетками.|ჯერ გახსენით უჯრედების შედეგი.|Öffnen Sie zuerst ein Ergebnis mit Zellen.|Ouvrez un résultat avec des cellules.|Abra un resultado con células.|Apri un risultato con cellule.
Choose a single rectangular V9 field.|Vali üks ristkülikukujuline V9 vaateväli.|Выберите одно прямоугольное поле V9.|აირჩიეთ ერთი მართკუთხა V9 ველი.|Ein einzelnes rechteckiges V9-Feld auswählen.|Choisissez un seul champ V9 rectangulaire.|Elija un único campo rectangular V9.|Seleziona un singolo campo rettangolare V9.
Saved layers stay on this slide when you change regions.|Salvestatud kihid jäävad piirkonna vahetamisel sellele preparaadile.|При переходе к другой области слои останутся на этом стекле.|უბნის შეცვლისას შენახული შრეები სლაიდზე რჩება.|Gespeicherte Ebenen bleiben beim Wechsel der Region auf diesem Schnitt.|Les calques restent visibles sur cette lame quand vous changez de région.|Las capas guardadas permanecen al cambiar de región en este portaobjetos.|I livelli salvati restano sul vetrino quando cambi regione.
Choose a result to add its points or mask.|Vali tulemus, et lisada punkte või maski.|Выберите результат, чтобы добавить точки или маску.|აირჩიეთ შედეგი წერტილების ან ნიღბის დასამატებლად.|Ergebnis auswählen, um Punkte oder Maske hinzuzufügen.|Choisissez un résultat pour ajouter ses points ou son masque.|Elija un resultado para añadir sus puntos o su máscara.|Scegli un risultato per aggiungere i punti o la maschera.
Point markers|Punktid|Метки клеток|წერტილები|Punktmarkierungen|Repères|Marcadores|Marcatori
Result mask|Tulemuse mask|Маска результата|შედეგის ნიღაბი|Ergebnismaske|Masque du résultat|Máscara del resultado|Maschera del risultato
"""

_LABELS += """
Minimum area|Vähim pindala|Минимальная площадь|მინიმალური ფართობი|Mindestfläche|Aire minimale|Área mínima|Area minima
Area unit|Pindalaühik|Единица площади|ფართობის ერთეული|Flächeneinheit|Unité de surface|Unidad de área|Unità di area
Original px²|Algpildi px²|Исходные px²|საწყისი px²|Originalbild px²|Image source px²|Imagen original px²|Immagine originale px²
Sample pixels (legacy)|Valimi pikslid (vana)|Пиксели выборки (старый)|ნიმუშის პიქსელები (ძველი)|Stichprobenpixel (alt)|Pixels échantillonnés (ancien)|Píxeles de muestra (anterior)|Pixel campionati (precedente)
Count at full resolution. Only the overlay is reduced.|Loendamine toimub täiseraldusvõimega. Vähendatakse vaid ülekatet.|Подсчёт идёт в исходном разрешении. Уменьшается только изображение слоя.|დათვლა ხდება სრული გარჩევადობით. მცირდება მხოლოდ შრე.|Zählung mit voller Auflösung. Nur die Überlagerung wird verkleinert.|Comptage en pleine résolution. Seule la superposition est réduite.|Recuento a resolución completa. Solo se reduce la superposición.|Conteggio a piena risoluzione. Si riduce solo il livello visivo.
Recheck count|Kontrolli loendust|Перепроверить подсчёт|გადაამოწმეთ რაოდენობა|Zählung prüfen|Revoir le comptage|Revisar recuento|Ricontrolla conteggio
Recheck count. Sampling may have removed small objects. Run again at full resolution.|Kontrolli loendust. Vähendamisel võisid väikesed objektid kaduda. Korda täiseraldusvõimega.|Перепроверьте подсчёт. При уменьшении могли пропасть мелкие объекты. Повторите анализ в исходном разрешении.|გადაამოწმეთ რაოდენობა. შემცირებისას მცირე ობიექტები შეიძლება დაიკარგოს. გაიმეორეთ სრული გარჩევადობით.|Zählung prüfen. Kleine Objekte können beim Verkleinern verloren gehen. Mit voller Auflösung wiederholen.|Vérifiez le comptage. Le sous-échantillonnage a pu masquer de petits objets. Relancez en pleine résolution.|Revise el recuento. El muestreo pudo eliminar objetos pequeños. Repita a resolución completa.|Ricontrolla il conteggio. Il campionamento può aver eliminato oggetti piccoli. Ripeti a piena risoluzione.
This protocol uses sampled pixels. Choose a minimum area in µm² or original px² before running a larger field.|Protokoll kasutab valimi piksleid. Suurema välja jaoks vali vähim pindala ühikutes µm² või algpildi px².|В этом протоколе размер задан в пикселях выборки. Для большого поля укажите минимум в мкм² или исходных px².|პროტოკოლი იყენებს ნიმუშის პიქსელებს. დიდი ველისთვის აირჩიეთ მინიმალური ფართობი µm² ან საწყის px²-ში.|Dieses Protokoll nutzt Stichprobenpixel. Für größere Felder eine Mindestfläche in µm² oder Originalbild-px² wählen.|Ce protocole utilise des pixels échantillonnés. Pour un champ plus grand, choisissez une aire en µm² ou px² de l’image source.|Este protocolo usa píxeles de muestra. Para un campo mayor, elija el mínimo en µm² o px² originales.|Il protocollo usa pixel campionati. Per campi più grandi scegli un minimo in µm² o px² originali.
Minimum area in µm² requires calibration on both axes.|Pindala ühik µm² nõuab mõlema telje kalibreerimist.|Для площади в мкм² нужна калибровка обеих осей.|ფართობისთვის µm²-ში საჭიროა ორივე ღერძის კალიბრაცია.|Für µm² müssen beide Achsen kalibriert sein.|La mesure en µm² exige l’étalonnage des deux axes.|El área en µm² requiere calibrar ambos ejes.|La misura in µm² richiede la calibrazione di entrambi gli assi.
The minimum area spans fewer than 3 pixels across. Check calibration or use a higher-resolution image.|Vähima pindala läbimõõt on alla 3 piksli. Kontrolli kalibreeringut või kasuta suurema eraldusvõimega pilti.|Диаметр круга минимальной площади меньше 3 пикселей. Проверьте калибровку или выберите снимок с более высоким разрешением.|მინიმალური ფართობის დიამეტრი 3 პიქსელზე ნაკლებია. შეამოწმეთ კალიბრაცია ან გამოიყენეთ მაღალი გარჩევადობის სურათი.|Der Mindestdurchmesser liegt unter 3 Pixeln. Kalibrierung prüfen oder ein höher aufgelöstes Bild verwenden.|Le diamètre minimal est inférieur à 3 pixels. Vérifiez l’étalonnage ou utilisez une image de meilleure résolution.|El diámetro mínimo es inferior a 3 píxeles. Revise la calibración o use una imagen de mayor resolución.|Il diametro minimo è inferiore a 3 pixel. Controlla la calibrazione o usa una risoluzione superiore.
Full-resolution analysis exceeds 4096 tiles. Select a smaller region.|Täiseraldusvõimega analüüs ületab 4096 paani. Vali väiksem piirkond.|В полном разрешении потребуется более 4096 фрагментов. Выберите меньшую область.|სრული გარჩევადობა მოითხოვს 4096-ზე მეტ ფილას. აირჩიეთ მცირე უბანი.|Mehr als 4096 Kacheln bei voller Auflösung. Kleinere Region wählen.|Plus de 4096 tuiles en pleine résolution. Réduisez la région.|Más de 4096 teselas a resolución completa. Seleccione una región menor.|Oltre 4096 riquadri a piena risoluzione. Seleziona una regione più piccola.
"""

def _load_labels():
    labels = {}
    for line in _LABELS.strip().splitlines():
        if not line.strip():continue
        columns = line.split("|")
        key = columns[0]
        if key in labels or len(columns) != len(LANGUAGES) or not all(columns):
            raise ValueError(f"Invalid translation row for {key!r}")
        labels[key] = dict(zip(LANGUAGES, columns))
    return labels


_TRANSLATIONS = _load_labels()


def tr(language, text):
    """Use the source text for an unknown language or label."""
    return _TRANSLATIONS.get(text, {}).get(language, text)
