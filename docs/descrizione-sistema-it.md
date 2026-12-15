# Parte A - Il progetto: cosa viene chiesto e cosa deve fare il sistema

## 1. Il contesto

*Monster Tamers* è il progetto del laboratorio di Advanced Software Engineering 2026/27. Si chiede di
costruire il **backend** di un gioco in cui il giocatore colleziona mostri, li organizza in una squadra e
li manda in incontri contro mostri selvatici. Non si chiede un gioco completo con grafica: si chiede un
**sistema software ben progettato**, installabile con un solo comando, sicuro, testato e documentato.

> **In parole semplici.** Il professore non valuta quanto è bello il gioco, ma *come è costruito il
> software*: architettura a microservizi, sicurezza, test, documentazione e capacità di spiegare le scelte.

## 2. Cosa chiede la traccia del professore

La traccia (*Functional Requirements*, otto sezioni) si può riassumere così.

| Area | Cosa viene chiesto, in parole semplici |
| --- | --- |
| **Architettura** | Microservizi avviabili con `docker compose up`. Ogni servizio espone API REST, comunica in HTTPS e salva i dati in un archivio. Il codice sta su GitHub, con un README con la sezione "Get started". Le dipendenze hanno la versione esatta. |
| **Frontend** | Un'interfaccia minima che gira **fuori** da Docker Compose e parla **solo** con l'API Gateway. Nessuna logica importante nel frontend. Il backend deve funzionare anche senza. |
| **Documentazione** (cartella `docs/`) | Relazione finale in PDF; file OpenAPI delle API pubbliche e interne; collezioni Postman/Bruno con test per almeno tre servizi interni; file Locust; copia del workflow GitHub Actions; backlog completato con criteri di accettazione e dipendenze. |
| **Assenza di "smell" architetturali** | L'architettura non deve avere difetti noti dei microservizi, a parte l'*Endpoint-based Interaction* (che è ammesso). |
| **Funzionalità principali** | Registrazione, login e progresso salvato; catalogo e collezione personale di mostri (ognuno con immagine e almeno due caratteristiche di gioco); preparazione di una squadra di dimensione limitata; incontri con esito che dipende da squadra e mostro (vittoria **e** sconfitta devono essere possibili); risultati, premi e progresso salvati in modo coerente; storico degli incontri. |
| **Regola chiave** | Il client **non** può comunicare l'esito: premi e storico li aggiorna il backend. Bisogna prevenire comportamenti fraudolenti e stati incoerenti. |
| **Test** | Test di componente (almeno 3 servizi interni, per ogni endpoint uno con input valido e uno non valido) e di integrazione con Postman/Bruno; test di prestazioni con Locust solo sul gateway; test che verificano i criteri di accettazione. |
| **Sicurezza** | Container senza privilegi di root; HTTPS ovunque con certificati autofirmati; input ripuliti e dati sensibili cifrati nel database; autenticazione OAuth2 con JWT (come nel laboratorio *Access Security*); analisi statica e delle dipendenze automatica; immagini Docker senza vulnerabilità critiche o alte. |
| **Valutazione** | Correttezza e usabilità (si deve poter installare ed eseguire seguendo la documentazione), qualità della documentazione, scelte progettuali giustificate, test, sicurezza (il professore proverà ad attaccare il sistema), funzionalità extra (fino a 3 punti). |
| **Backlog** | Vanno realizzate tutte le user story **rosse e gialle**; le **verdi** sono facoltative e danno un voto più alto. Qui sono realizzate **tutte**, anche le verdi. |

## 3. Cosa deve fare il sistema

### 3.1 Il ciclo di gioco

Il cuore del gioco è un ciclo: **preparare → incontro → risultato → progresso.**

1. **Registrarsi e accedere.** Il giocatore crea un account e riceve subito **3 mostri iniziali**.
2. **Consultare il catalogo** (pubblico: 13 mostri, di 5 elementi e 4 rarità) e la **propria collezione**.
3. **Preparare una squadra** da 1 a 3 mostri, scelti solo fra quelli posseduti.
4. **Affrontare un incontro** (ce ne sono 10, di difficoltà crescente da 1 a 10) con una delle proprie squadre.
5. **Vedere il risultato**: il server calcola l'esito; se il giocatore vince guadagna esperienza e,
   con una certa probabilità, **un nuovo mostro**; se perde guadagna meno esperienza.
6. **Rivedere lo storico** di tutti gli incontri, con i dettagli di ciascuno.

Il progresso (livello, esperienza, collezione, squadre, storico) è **permanente**: anche riavviando tutto,
al prossimo accesso il giocatore ritrova ogni cosa.

### 3.2 Esempio di una partita

Un giocatore, *ash*, si registra e riceve Cinderpup, Flameox e Pyrelisk (tutti di fuoco). Crea la squadra
"Starter squad" con i tre mostri e affronta l'incontro *Forest Ambush*, contro Sproutle (difesa 8, vita 55).
Il server calcola:

* la **potenza della squadra** = somma degli attacchi (+10% per livello sopra 1) = 14 + 22 + 30 = **66**;
* la **soglia** da superare = (difesa × 3 + vita) × fattore della difficoltà = (8 × 3 + 55) × 0,73 = **57,7**;
* il **punteggio** = potenza × (1 + bonus elemento) × un fattore casuale fra 0,7 e 1,3 = **78,33**.

Il punteggio (78,33) supera la soglia (57,7): **vittoria**, il giocatore guadagna 20 PE (punti esperienza)
e, una volta su due, un nuovo mostro. Con la stessa squadra *Ashfall Ridge* (Flameox, difficoltà 4, soglia
73,9) invece si vince una volta su tre circa: servono mostri di livello più alto (crescono da soli combattendo) o mostri migliori, e la squadra si cambia in qualsiasi momento. Sia il successo
sia il fallimento sono quindi possibili, e il risultato dipende da squadra e mostro. Il risultato resta nello
storico e i PE restano nel profilo.

### 3.3 Cosa il sistema deve garantire

* **Il server decide**: il client non può inviare "ho vinto" né inventare premi.
* **Coerenza**: risultato, premio ed esperienza si salvano insieme, oppure non si salva niente.
* **Appartenenza**: ognuno vede e usa solo i propri dati (squadre, collezione, storico).
* **Sicurezza**: nessuno deve poter entrare nei dati altrui né portare il sistema in uno stato incoerente.
* **Operatività**: chi riceve il progetto deve poterlo avviare e provare seguendo il README.

---

# Parte B - Come è fatto il sistema

## 4. L'architettura in breve

```
 browser (contenitore frontend, http://localhost:8000)        curl / Newman / Locust
            \                                                      /
             \------------ HTTPS, TLS 1.3, token nell'intestazione --/
                                       |
                                 +-----v-----+
                                 |  gateway  |  :8443, l'unica porta pubblicata
                                 +-----+-----+  tabella delle rotte, JWT, limiti, CORS
        +---------+----------+---------+----------+-----------+
        v         v          v         v          v           v
     +------+ +--------+ +--------+ +-------+ +----------+ +---------+
     | auth | |players | |monsters| | teams | |encounters| | history |
     +--+---+ +---+----+ +---+----+ +---+---+ +----+-----+ +----+----+
        |         |          |          |          |            |
        +---------+----------+----+-----+----------+------------+
                                   v    (HTTPS + token di servizio firmato)
                             +------------+
                             | db-manager |  l'unico che parla SQL
                             +-----+------+
                                   v    (TLS verificato, un ruolo per chiamante)
                             +------------+
                             | PostgreSQL |  cinque server, uno per servizio
                             +------------+
```

| Componente | Cosa fa | Perché esiste |
| --- | --- | --- |
| **gateway** | È l'unico punto d'ingresso pubblico (porta 8443). Inoltra solo le rotte previste, controlla il token e applica i limiti di richieste. | Un solo punto da proteggere; i servizi interni non sono raggiungibili da fuori. |
| **auth** | Registrazione, login, logout, cifratura delle password, emissione dei token. | Isola il materiale più delicato (credenziali, chiave di firma). |
| **players** | Profilo, livello, esperienza, collezione, mostri iniziali (e la scelta del primo), soprannomi, esperienza dei mostri, amici. | È il proprietario dei dati del giocatore. |
| **monsters** | Catalogo pubblico e immagini (SVG generate al volo). | Dati di sola lettura, molto richiesti: si possono mettere in cache. |
| **teams** | Creare, modificare, eliminare e validare squadre. | Le regole delle squadre cambiano indipendentemente dal resto. |
| **encounters** | Elenco degli incontri, calcolo dell'esito, battaglie interattive e duelli fra amici. | Contiene le regole di gioco. |
| **history** | Vista in sola lettura degli incontri passati. | Separa la lettura dalla scrittura. |
| **db-manager** | Autorizza, convalida ed esegue ogni richiesta al database; nessuno scrive SQL altrove. | Un unico confine per l'accesso ai dati (ed è l'unico "smell" ammesso dal professore). |
| **db-auth, db-players, db-monsters, db-teams, db-encounters** | Un server PostgreSQL per ogni proprietario dei dati, ciascuno con TLS, volume, certificato e password propri e un ruolo ristretto. | Persistenza permanente; il guasto o la compromissione di un archivio non coinvolge gli altri. |
| **init** | Job che parte una volta sola e genera segreti, chiavi e certificati. | Nessun segreto sta nel repository o nelle immagini. |

Tutto, tranne il gateway, vive su una rete Docker interna **senza porte pubblicate**. Il frontend gira in un
contenitore a parte, **fuori** da quella rete, e parla solo col gateway.

## 5. Il percorso di una richiesta (un incontro)

1. Il **gateway** confronta (servizio, metodo, percorso) con la propria tabella: se non c'è, risponde 404 o
   405. Poi verifica il token (firma, scadenza, emittente, destinatario), controlla che non sia stato revocato
   col logout, applica il limite di richieste e inoltra la chiamata in HTTPS con un identificativo di richiesta.
2. Il servizio **encounters** convalida di nuovo il contenuto (non si fida del gateway), poi chiede la squadra
   a **teams** e il modello dell'incontro al database, **in parallelo**.
3. Chiede a **players** la collezione. Entrambe le chiamate interne portano un **token di servizio** (valido
   60 secondi, firmato con la chiave del chiamante) **e** il token del giocatore: così un servizio non può
   leggere i dati di un giocatore che non sta facendo la richiesta.
4. Calcola l'esito con funzioni pure (`encounter_rules.py`) e sceglie un eventuale premio (un mostro che il
   giocatore non possiede ancora).
5. Invia il risultato al **db-manager** (`POST /db/encounters/resolution`). Il risultato sta su due server,
   quindi il db-manager esegue un **commit a due fasi**: premio ed esperienza vengono applicati con il ruolo di
   *players* e *preparati* (`PREPARE TRANSACTION`) sul server dei giocatori; la riga dell'incontro, che è la
   *decisione*, viene scritta sul server degli incontri; infine la transazione preparata viene confermata
   (`COMMIT PREPARED`). Se il db-manager si ferma nel mezzo, un processo di recupero in background cerca la
   riga: se c'è conferma, se non c'è annulla. Le quantità (20 o 5 PE, nessuna per la fuga, premio solo se vince)
   le decide il db-manager, non il chiamante.
6. La risposta torna indietro con esito, dettagli e nuovo progresso. L'identificativo di richiesta è nel log
   di ogni servizio attraversato: `grep rid=<id>` mostra l'intero percorso.

   Ogni servizio scrive una riga per richiesta nello stesso formato (ora UTC, livello, servizio, `rid=`,
   messaggio): 2xx/3xx sono INFO, 4xx WARNING, 5xx ERROR. Gli eventi di sicurezza e di gioco usano coppie
   `chiave=valore` con i valori a rischio tra virgolette, così nessun utente può falsificare una riga.
   La sessione (30 minuti) si rinnova da sola con `POST /auth/refresh` finché il giocatore è attivo (il vecchio token è revocato, e il login finisce comunque dopo 8 ore); solo una pagina inattiva mostra, negli ultimi due minuti, un
   avviso con il conto alla rovescia e il pulsante «Stay signed in»; dopo un `429` o `503` con `Retry-After` un avviso conta l'attesa e i pulsanti
   non inviano richieste finché non finisce. Un corpo che non è JSON riceve `415`.

## 6. Le regole di gioco

Il bilanciamento è misurato: con i tre mostri iniziali a livello 1 la lotta rapida si vince circa l'89%, 71%, 49%, 30% e 12% delle volte alle difficoltà 1..5, e quasi mai oltre la 6 (la battaglia a turni dà valori equivalenti, in 4-7 turni); ogni incontro richiede circa un livello in più del precedente e alla difficoltà 10 servono livello 10 e una buona collezione; un solo mostro non vince mai. Le percentuali sono verificate a ogni build da `tests/unit/encounters/test_balance.py`, tabella in `docs/game-rules.md`.

* **Squadra**: da 1 a 3 mostri, tutti del giocatore, senza ripetizioni; al massimo 20 squadre per giocatore.
* **Potenza** = somma degli attacchi dei mostri della squadra, +10% per ogni livello sopra 1.
* **Soglia** = (difesa × 3 + vita) del mostro selvatico × un fattore per difficoltà (tabella con dieci valori, difficoltà 1..10), tarato
  con una simulazione sui dieci incontri predefiniti.
* **Vantaggio di elemento**: fuoco batte natura, natura batte acqua, acqua batte fuoco; aria e terra si battono
  a vicenda. Dà fino a +15% in base alla quota di mostri avvantaggiati.
* **Punteggio** = potenza × (1 + 0,15 × vantaggio) × un numero casuale fra 0,7 e 1,3. Si vince se
  **punteggio ≥ soglia**.
* **Premi**: vittoria = +10 PE più 10 per ogni punto di difficoltà (da 20 a 60: l'incontro
  più facile non conviene ripeterlo all'infinito) e il 50% di probabilità di un nuovo mostro (più facili i comuni, più rari i
  leggendari); sconfitta = +5 PE e nessun premio. Mai due volte lo stesso mostro.
* **Livello** = min(10, 1 + PE ÷ 100). È una colonna *generata* dal database: nessun servizio può scriverla, quindi
  livello ed esperienza non possono divergere.
* **Mostro iniziale (US-07)**: alla registrazione si può indicare `first_monster_id` fra i mostri comuni; gli
  altri due sono quelli predefiniti.
* **Soprannomi ed esperienza dei mostri (US-13)**: un mostro può avere un soprannome (1-30 caratteri). I mostri
  salgono di livello da soli: ogni mostro della squadra che ha combattuto guadagna gli stessi PE del giocatore
  (vittoria 10 + 10 per difficoltà, sconfitta 5) e il livello è `min(10, 1 + PE / 100)` (massimo 10), calcolato dal database (nessun
  servizio può scriverlo). I PE dei mostri sono applicati nella stessa transazione a due fasi dei PE del
  giocatore, solo ai mostri del giocatore stesso. Collezione e risultato dell'incontro mostrano PE e livello.
* **Battaglie interattive (US-21, US-22)**: `POST /encounters/battles` apre una battaglia che si gioca azione
  per azione (`attack`, `capture`, `flee`). L'attacco infligge danno al mostro selvatico, che poi risponde
  colpendo il primo mostro ancora in piedi; la difficoltà scala vita e attacco del selvatico con una tabella (`WILD_SCALE`), così le battaglie
  durano 4-6 turni e una squadra debole viene sconfitta; la cattura riesce con una probabilità che dipende dalla rarità e
  cresce quando il selvatico è indebolito (non si può catturare un mostro già posseduto); la fuga riesce una
  volta su due e chiude la battaglia come `fled` (nessuna PE, nessun premio). Si ha al massimo una battaglia
  aperta (si riprende con `GET /encounters/battles/current`; dopo 30 minuti senza azioni è abbandonata). Lo stato
  è salvato dopo ogni azione con un contatore `turn`: due azioni parallele non possono applicarsi entrambe (la
  seconda riceve 409), e il risultato finale chiude la battaglia nella stessa transazione, così una battaglia
  finisce una volta sola.
* **Amici e duelli (US-26, US-27)**: si chiede l'amicizia per nome utente; l'altro accetta o rifiuta; se si
  chiedono a vicenda, diventano amici subito. Un amico si sfida con una delle proprie squadre (`POST
  /encounters/duels`; un non amico riceve 403): la squadra dello sfidante resta nascosta finché l'amico non
  risponde con la sua. Il duello si combatte una volta confrontando i punteggi delle due squadre, non dà PE né
  premi e mostra a entrambi vincitore e squadre. Un estraneo riceve sempre 404.
* **Casualità**: viene dal sistema operativo (`SystemRandom`), quindi non è prevedibile dai risultati passati.

## 7. I dati e la loro proprietà

Cinque server PostgreSQL, ciascuno con **un solo servizio proprietario**, uno schema e un ruolo database dedicati:

| Schema | Tabelle | Note |
| --- | --- | --- |
| `auth_data` | `credentials`, `revoked_tokens` | hash della password, cifrato anche nella colonna; i token revocati scadono e vengono ripuliti |
| `players_data` | `players`, `player_monsters`, `friendships` | `level` è generato da `xp`; il vincolo `(player_id, monster_id)` impedisce i doppioni; una sola amicizia per coppia |
| `monsters_data` | `monsters` | il catalogo iniziale |
| `teams_data` | `teams`, `team_slots` | un *trigger* con blocco per giocatore applica il limite di 20 squadre anche in parallelo |
| `encounters_data` | `encounter_templates`, `encounters`, `battles`, `duels` | l'incontro conserva una copia (*snapshot*) di squadra e avversario: lo storico resiste a modifiche future; la battaglia conserva lo stato in JSON e un contatore `turn`; il duello conserva la copia della squadra dello sfidante |

> **Regola d'oro.** Un servizio *scrive* solo le proprie tabelle. L'unico effetto che attraversa i server
> (premio ed esperienza di un incontro) lo applica il db-manager **con il ruolo del proprietario**, e lo
> conferma insieme alla riga dell'incontro con un commit a due fasi. Così il servizio *encounters* non ha
> **nessun diritto** sulle tabelle dei giocatori, e sono le regole del proprietario a stabilire le quantità.
> Tra server diversi non possono esistere chiavi esterne: i riferimenti (il mostro di una collezione, il
> giocatore di una squadra) li verifica il db-manager (`references.py`) prima di scrivere.

## 8. La sicurezza, a strati

1. **Ingresso.** Tabella delle rotte "tutto vietato salvo il consentito"; solo TLS 1.3; limiti di richieste al
   minuto (login 60 per indirizzo e 10 per indirizzo+account; registrazione 30; incontri 30 per giocatore; 300
   per giocatore e 1200 per indirizzo anonimo sul resto); limite sulla dimensione del corpo; CORS ristretto al
   frontend; errori sempre in JSON uniforme, senza dettagli interni.
2. **Identità.** Token utente EdDSA di 30 minuti, rinnovabili con `/auth/refresh` (a uso singolo, al massimo 8 ore dalla password) e revocabili col logout **in ogni servizio che li verifica** (non solo al gateway); token di servizio asimmetrici Ed25519 di
   60 secondi (nessun segreto condiviso); sulle rotte interne serve anche il token del proprietario dei dati.
3. **Dati.** Password con scrypt *più* cifratura AES-256-GCM nella colonna; solo SQL parametrizzato; un ruolo
   database per servizio (il database stesso nega ciò che la policy non elenca).
4. **Esecuzione.** Contenitori non-root, filesystem in sola lettura, nessuna capability, memoria e processi
   limitati; ogni contenitore monta solo le proprie chiavi.
5. **Catena di fornitura.** Versioni esatte ovunque, un'immagine per servizio con le sole dipendenze che usa,
   pip-audit, Trivy su ogni immagine, Dependabot; nessun segreto nel repository.

Il modello delle minacce è in `THREAT_MODEL.md`. Un servizio compromesso può ancora fare ciò che il suo ruolo
consente (ad esempio *encounters* può registrare un incontro per qualunque giocatore, che vale 20 o 5 PE).

## 9. Resilienza e prestazioni

* **Interruttore di circuito** per ogni dipendenza (dopo 5 errori risponde subito 503 e riprova dopo 10 s),
  timeout separati di connessione e lettura, nuovi tentativi limitati solo per richieste sicure. Un timeout è
  504, un circuito aperto 503, un altro guasto a monte 502.
* **Cache del catalogo**: se il database è irraggiungibile, il catalogo si serve comunque dalla cache.
* **Parallelismo**: più thread per processo, pool di connessioni dimensionato sui thread, ricerche
  indipendenti in parallelo, hash delle password a turno per non esaurire la memoria.
* **Costo delle richieste**: paginazione a cursore, una sola query per squadra e membri, `ETag`/`304`, indici
  verificati con i piani di query.
* **Misure** (un solo PC a 4 core, tutto sullo stesso computer): con 100 utenti virtuali nessun errore,
  mediana 18 ms, un incontro 35 ms di mediana.

---

# Parte C - Le consegne richieste dal professore: come sono state soddisfatte

## 10. Le consegne, una per una

| Consegna | Come è stata soddisfatta | Dove / come si verifica |
| --- | --- | --- |
| **`docker compose up` avvia tutto** | `docker-compose.yml` con gateway, sei servizi, db-manager, cinque server PostgreSQL e job `init`. Non serve alcun file di configurazione. | CI costruisce e avvia lo stack; test `test_the_backend_is_one_compose_file_with_a_microservice_each` |
| **REST, HTTPS, archivio per servizio** | Servizi Flask su TLS 1.3; un server PostgreSQL per proprietario dei dati, con schema, ruolo, volume e password propri. | `docs/openapi/`, `test_db_isolation_live`, test d'integrazione |
| **README con "Get started"** | `README.md`: installazione, avvio, passo-passo dell'API con gli output attesi, test e risultati attesi. | test sulla presenza del README |
| **Versioni esatte delle dipendenze** | Ogni `requirements.txt` fissa `==` (anche le transitive); anche l'ambiente di build di `common`. | test dedicato, `pip-audit` in CI |
| **Frontend fuori da Compose** | `frontend/` ha un Dockerfile e un `docker run` propri; chiama solo `https://localhost:8443/api/v1`; nessuna logica di gioco. Il README spiega come avviarlo. | test sulle porte pubblicate; test Node del frontend |
| **OpenAPI delle API pubbliche e interne** | `docs/openapi/gateway.yaml` scritto a mano (schemi, esempi, errori); i sei file dei servizi **generati** da quello; `db-manager.yaml`. | test di validità OpenAPI; un audit controlla che le risposte reali rispettino gli schemi (51/51) |
| **Collezioni Postman/Bruno, ≥ 3 servizi** | `docs/postman/`: tutti e sei i servizi + una collezione di accettazione; per ogni endpoint una richiesta valida e una non valida; le stesse richieste si riusano attraverso il gateway. | Newman in CI: 13 esecuzioni, 0 asserzioni fallite |
| **Locust, solo sul gateway** | `tests/locust/locustfile.py`: registrazione, collezione, squadra, incontri, storico, catalogo. | risultati in `docs/performance.md` |
| **Copia del workflow GitHub Actions** | `docs/github-actions/ci.yml`, identico a `.github/workflows/ci.yml`. | test che confronta le due copie |
| **Backlog completato** | `docs/backlog.md` e il foglio Excel, **generati** da un'unica tabella dati; criteri in Given/When/Then, dipendenze, test che li provano. | la CI rigenera e confronta |
| **Relazione finale in PDF** | **Non è ancora nel repository**: serve il template del corso. Questo documento fornisce il materiale. | - |
| **Architettura senza "smell"** | Un solo ingresso pubblico, un proprietario per ogni dato, dipendenze remote esplicite, timeout e interruttori, controlli di salute, CI/CD, nessun segreto nel codice. | `docs/architecture.md`, `THREAT_MODEL.md` |
| **Il client non comunica l'esito** | L'esito lo calcola *encounters* e lo salva il db-manager; il corpo della richiesta con campi come `outcome` o `xp_gained` viene ignorato. | `test_progress_integrity`, collezione di accettazione |
| **Container senza privilegi** | Utente non-root (uid 10001, postgres 70, frontend 101), `cap_drop: ALL`, filesystem in sola lettura. | `test_no_container_runs_as_root` |
| **HTTPS con certificati autofirmati** | `init` crea una CA privata e un certificato per servizio; TLS 1.3; la verifica del certificato non è mai disattivata. | `test_tls_verification_is_never_switched_off` |
| **Input ripuliti, dati sensibili cifrati** | Validazione in **ogni** servizio; il db-manager accetta solo tabelle e colonne in elenco; colonne AES-256-GCM; hash scrypt. | `test_service_input_validation`, `test_crypto`, audit |
| **OAuth2 con JWT** | Login con password come in OAuth2 (RFC 6749 §4.3): il form standard `grant_type=password` oppure JSON; risposta `access_token`, `token_type: Bearer`, `expires_in`, mai in cache; errori con i codici OAuth2 (`invalid_request`, `unsupported_grant_type`, `invalid_grant`); token EdDSA con `iss`, `aud`, `exp`, `jti`; logout che revoca il token (lista controllata dal gateway e da ogni servizio); 401/403 corretti. | `test_gateway_hardening`, `test_service_identity`, accettazione |
| **Analisi statica e delle dipendenze, immagini pulite** | Ruff, bandit, pip-audit su ogni file di requisiti, Trivy su 11 immagini (fallisce con vulnerabilità HIGH/CRITICAL), Dependabot. | job `quality` e `stack` della CI |
| **Test sui criteri di accettazione** | Regole di gioco, appartenenza, esiti, persistenza: collezione di accettazione e `tests/integration/`. | CI |

## 11. Le user story

Tutte le story **rosse e gialle** (obbligatorie) sono realizzate: **US-01, 02, 03, 05, 06, 09, 10, 11, 12,
14, 15, 16, 17, 18, 19, 20, 23, 24, 25, 28.**

| Story | Cosa può fare il giocatore | Realizzata da |
| --- | --- | --- |
| US-01 Creare un account | `POST /auth/register`: nome di 3-20 caratteri (lettere, cifre, `_`), password di 8-128 caratteri | `services/auth/` |
| US-02 Accedere | `POST /auth/login` restituisce un token di 30 minuti | `services/auth/`, `user_tokens.py` |
| US-03 Ritrovare i progressi | Tutto sta in PostgreSQL; un riavvio o un nuovo accesso non cambia nulla | schema `players_data` sul server `db-players`, volume `db_players_data` |
| US-05 Dati dell'account protetti | scrypt + AES-256-GCM; nessuna credenziale esce da alcuna API | `password_hashing.py`, `column_encryption.py` |
| US-06 Mostri iniziali | 3 mostri alla registrazione, senza duplicati anche se la richiesta viene ripetuta | `services/players/player_creation.py` |
| US-09 I miei mostri | `GET /players/me/monsters` | `services/players/` |
| US-10, US-11 Catalogo e immagine | `GET /monsters`, `/monsters/{id}`, `/monsters/{id}/image`: pubblici, in cache, con `ETag` | `services/monsters/` |
| US-12 Mostro vinto aggiunto | Una vittoria può aggiungere un mostro non posseduto | `encounter_rules.pick_reward`, `encounter_results.py` |
| US-14, 15, 16 Squadre | Creare, sostituire, eliminare, validare (`GET /teams/{id}/validation`) | `services/teams/` |
| US-17 Incontri disponibili | `GET /encounters` | `services/encounters/` |
| US-18, 19 Avviare e risolvere | `POST /encounters`: lo decide il server | `encounter_rules.py`, `encounter_resolution.py` |
| US-20 Dettagli del risultato | `GET /encounters/{id}` | `services/encounters/` |
| US-23, 24 Storico | `GET /history` (paginato a cursore) e `GET /history/{id}` | `services/history/` |
| US-25 Protezione da manomissione e perdita | una transazione per risultato+premio+PE; incremento atomico; limiti nel database | `encounter_results.py`, `db/schema/*.sql` |
| US-28 Interfaccia semplice | pagina statica con cinque schede: Gioca (avversari con il mostro selvatico, battaglie interattive con attacco, cattura e fuga, incontri rapidi, resoconto con il motivo del risultato, le mosse e gli XP del giocatore e di ogni mostro), Squadre (crea, modifica, verifica, elimina, usa in Gioca), I miei mostri (livello ed esperienza), Storico (pagine da 5 o 10 con dettaglio e mosse) e Tutti i mostri; accesso e registrazione con scelta del primo mostro ed errori sotto i campi | `frontend/` |
| US-04, US-08 (facoltative) | Avatar e fazione con `PATCH /players/me` | `services/players/` |
| US-07 (facoltativa) Scegliere il primo mostro | `first_monster_id` alla registrazione, fra i mostri comuni | `player_creation.py` (`choose_starters`), `account_registration.py` |
| US-13 (facoltativa) Migliorare o personalizzare | `PATCH /players/me/monsters/{id}` (soprannome); i mostri salgono di livello da soli combattendo (PE e livello in collezione e in `progress.monsters`) | `services/players/app.py`, `monster_training.py` |
| US-21, US-22 (facoltative) Lasciare un incontro, scegliere le azioni | Battaglia interattiva: `attack`, `capture`, `flee` | `battle_rules.py`, `battle_flow.py`, `battle_operations.py` |
| US-26 (facoltativa) Amici | `/players/me/friends`: chiedere, accettare, rimuovere | `friend_list.py`, `friend_operations.py` |
| US-27 (facoltativa) Sfidare un amico | `POST /encounters/duels` per sfidare, `PATCH /encounters/duels/{id}` per accettare o rifiutare; nessuna PE | `duel_rules.py`, `duel_flow.py`, `duel_operations.py` |

---

# Parte D - I problemi incontrati e come sono stati risolti

Durante il lavoro il sistema è stato **attaccato e messo sotto stress** con ogni tecnica a disposizione:
analisi del codice (*white box*), attacchi dall'esterno (*black box*), invio di migliaia di richieste
malformate (*fuzzing*), prove di concorrenza e test di carico. Ogni difetto trovato è stato corretto **e
trasformato in un test** che impedisce che ricompaia. Di seguito i problemi, raggruppati.

## 12. Sicurezza: i problemi del primo test di penetrazione

| Problema | Perché era grave | Come è stato risolto |
| --- | --- | --- |
| **Accesso ai dati altrui con un percorso truccato** (`/players/../internal/players/<vittima>/monsters`) restituiva la collezione di chiunque, e permetteva di creare giocatori | **Critico**: il gateway girava la richiesta a un'interfaccia interna aggiungendo anche la chiave interna | Il gateway inoltra **solo** le rotte di una tabella esplicita; la chiave interna condivisa è stata eliminata del tutto, sostituita da firme asimmetriche per servizio; test di regressione |
| **Enumerazione degli utenti**: il login impiegava ~100 ms per un utente esistente e ~17 ms per uno inesistente | Un attaccante poteva capire quali nomi esistono dal tempo di risposta | Per gli utenti inesistenti si verifica comunque un hash fittizio: stesso tempo, stessa risposta |
| **Nessun limite alle richieste**: 30 incontri portavano un nuovo giocatore a livello 3 con 12 mostri in pochi secondi | Abuso di gioco e forza bruta sulle password | Limiti di richieste su login, registrazione, incontri e (in seguito) su ogni rotta; risposta 429 con `Retry-After` |
| **Intestazioni e TLS deboli**: `Server: gunicorn`, nessun HSTS/CSP, TLS 1.2 accettato | Informazioni utili all'attaccante | Intestazioni di sicurezza ovunque, `Server` neutro, solo TLS 1.3, CSP per il frontend |
| **Il token non verificava emittente e destinatario** | Un token di un altro sistema avrebbe potuto essere accettato | Le rivendicazioni `iss` e `aud` sono obbligatorie e verificate |
| **Il container del database era scrivibile e con tutte le capability** | Isolamento più debole | `read_only: true`, `cap_drop: ALL` |

## 13. Robustezza: errori scoperti inviando dati malformati

Un errore del *cliente* non deve mai diventare un errore del *server* (5xx). Il fuzzing ha trovato questi casi:

| Problema | Come è stato risolto |
| --- | --- |
| Un carattere NUL nel nome di login arrivava a PostgreSQL e diventava un 500 (502 dal gateway) | Ogni servizio rifiuta il NUL (anche come `\u0000` o `%00`) con 400 |
| Un nome di login di 5000 caratteri rendeva troppo lunga la richiesta interna: 502 | Controllo della forma del nome prima di ogni query, con la stessa risposta 401 |
| Un JSON rotto veniva letto come vuoto | Risposta **400** "not valid JSON" |
| Identificativi `0`, negativi o enormi (`/teams/0`) arrivavano al database: 502 | Convertitore di URL (404) e validazione `is_row_id` (400) |
| Nomi di squadra oltre 40 caratteri troncati in silenzio | Ora è un 400 |
| Un valore del tipo sbagliato (un numero al posto di un UUID) dava 500 nel db-manager | Mappato a 400 `invalid database value` |
| Gli errori generati da gunicorn stesso (URL troppo lungo, intestazioni enormi) erano **pagine HTML** | Configurazione condivisa che risponde nello stesso JSON dell'API, senza ripetere il testo del parser |
| `Ash` e `ash` erano due account diversi | Un solo nome canonico (minuscolo), imposto dal servizio e da un `CHECK` nel database |
| Un corpo troppo grande (413) lasciava dati non letti sulla connessione e rompeva la richiesta successiva | Il 413 svuota prima il corpo |
| Subito dopo l'avvio, le prime richieste parallele ricevevano 503 mentre si caricava la lista dei revocati | Le richieste attendono il primo caricamento; un caricamento fallito si riprova entro un secondo |

Risultato dopo le correzioni: **1128 richieste malformate al gateway e 8526 al db-manager, con zero errori 5xx**,
tutte le risposte d'errore nella forma problem details (RFC 7807, `application/problem+json`: `type`, `title`, `status`, `detail`, più `error` e `message`), nessun dettaglio interno esposto.

## 14. Concorrenza e coerenza dei dati

| Problema | Come è stato risolto |
| --- | --- |
| **Limite di squadre aggirabile**: 40 richieste parallele creavano 21 squadre invece di 20 | Un *trigger* del database applica il limite con un blocco per giocatore; la creazione è una sola transazione (nessuna squadra a metà). 8 serie da 40 richieste si fermano sempre a 20 |
| **Due vittorie simultanee potevano scegliere lo stesso premio** | Il vincolo di unicità respinge la seconda; il servizio rilegge la collezione e riprova (fino a 3 volte) |
| **Modifica di squadra a metà**: poteva salvare il nome ma non i membri, o leggere dati vecchi | Un'unica operazione che blocca la squadra, verifica l'appartenenza e sostituisce i membri nella stessa transazione |
| **Registrazioni parallele dello stesso nome** | Esattamente un account; un tentativo ripetuto con la stessa password è idempotente |
| **Risposta persa durante la registrazione**: poteva lasciare il nome riservato senza profilo | La registrazione è in due fasi (credenziale "in sospeso", poi profilo); un nuovo tentativo riprende dal punto giusto e le credenziali in sospeso non possono accedere |
| **Guasto del database scambiato per un conflitto**: un logout poteva essere confermato senza essere salvato | Il db-manager distingue dato non valido (400), vincolo (409), indisponibilità (503), errore imprevisto (500) |
| **Tabella dei token revocati che cresceva senza fine** | Le righe scadute si cancellano al logout e c'è un indice sulla scadenza |
| **Il gateway poteva dimenticare logout**: l'auth restituiva solo i primi 500 revocati | L'auth legge tutte le pagine; il gateway sostituisce la cache solo dopo una risposta riuscita e non accetta richieste protette finché non ha un primo elenco |
| **La revoca era controllata solo al gateway**: un servizio interno raggiunto direttamente accettava un token ormai disconnesso | Ogni servizio che verifica un token utente (gateway, players, teams, encounters, history) consulta la stessa lista di revocati (`ase_common/revocation.py`), aggiornata ogni 5 secondi da `/internal/revoked` dell'auth; se la lista non è disponibile risponde 503 (fallisce in modo sicuro). Test dal vivo: un token disconnesso è rifiutato anche dai servizi chiamati direttamente |
| **Due azioni parallele nella stessa battaglia**, o un'azione su una battaglia già finita | Il contatore `turn` è confrontato dal db-manager (*compare and set*): la seconda azione riceve 409; la battaglia si chiude nella stessa transazione del risultato |
| **Il db-manager si ferma fra i due commit** (premio senza incontro o incontro senza premio) | Commit a due fasi con recupero automatico delle transazioni in dubbio (riga presente: conferma; assente: annulla). Test dal vivo `test_two_phase_commit_live` |

Prova: 24 incontri in parallelo sullo stesso account → righe di storico = incontri accettati e PE = somma
dei risultati.

## 15. Il database

| Problema | Come è stato risolto |
| --- | --- |
| Il servizio giocatori poteva sovrascrivere PE, ID o nome attraverso gli aggiornamenti del profilo | Gli aggiornamenti consentono solo `avatar` e `faction`; le PE le incrementa soltanto la risoluzione dell'incontro; PostgreSQL nega comunque la scrittura |
| PostgreSQL non imponeva TLS verificato e il db-manager si collegava come superutente | Certificato PostgreSQL e password applicativa separata; TLS 1.3 obbligatorio; ruolo applicativo non proprietario con permessi espliciti; client in modalità `verify-full` |
| Il servizio sembrava pronto anche senza database; attese senza limiti | Sonda `/ready` che esegue `SELECT 1`; timeout di connessione (3 s), di query (5 s) e di blocco (3 s) |
| Filtri sbagliati ignorati in silenzio, liste di interi troncate | Validazione completa prima dell'esecuzione |
| **Un solo server PostgreSQL condiviso** (limite dichiarato in precedenza) | **Risolto**: un server per proprietario dei dati (`db-auth`, `db-players`, `db-monsters`, `db-teams`, `db-encounters`), ciascuno con volume, certificato e password propri; il db-manager tiene un pool di connessioni per server; niente più chiavi esterne fra servizi (le sostituisce `references.py`); i permessi sono generati per server (`db/access/<server>.sql`) |
| **Proprietà dei dati impura**: il servizio *encounters* aveva diritti di scrittura sulle tabelle dei giocatori | **Risolto**: il db-manager applica premio e PE con il ruolo del proprietario nella stessa transazione; *encounters* non ha più alcun diritto su quelle tabelle; l'ACL, i test, il fuzzer e la documentazione sono aggiornati |

## 16. Lo storico

| Problema | Come è stato risolto |
| --- | --- |
| Le righe più vecchie erano irraggiungibili (nessun cursore) | Paginazione a cursore con intestazione `Link: ...; rel="next"`, ordinata per data e ID per gestire i pari merito |
| Uno *snapshot* malformato poteva rompere un'intera pagina | La sintesi tollera campi mancanti o di tipo sbagliato |
| Il dettaglio verificava l'appartenenza troppo tardi | Si interroga per ID incontro **e** ID giocatore verificato; un cursore altrui restituisce una pagina vuota |
| Il browser non poteva leggere le pagine vecchie e poteva mostrare lo storico di un altro account | Pulsanti "Older"/"Newest", pulizia al login e al logout, nessuna risposta tardiva che sovrascrive |

## 17. Prestazioni

| Problema | Come è stato risolto |
| --- | --- |
| Poca concorrenza per processo | Processi con più thread (gthread): la latenza degli incontri si è dimezzata |
| Le connessioni al database si chiudevano oltre la prima | Pool con una connessione per thread, sempre aperte |
| **Processi di auth terminati per memoria** durante i picchi di registrazioni (scrypt usa 32 MiB per hash) | Gli hash si eseguono **a turno** per processo; il resto del servizio continua a funzionare |
| Due query separate per squadra e membri | Una sola `JOIN` |
| Il catalogo veniva riletto spesso | Cache di 5 minuti, indice per ID, `ETag`/`304` |

Sono stati aggiunti test che misurano il costo di ogni operazione (non deve crescere con i dati), i piani delle
query (devono usare gli indici) e il numero di chiamate al database per richiesta.

## 18. Docker, immagini e integrazione continua

| Problema | Come è stato risolto |
| --- | --- |
| Trivy segnalava vulnerabilità alte (libxml2 nell'immagine del database; libzstd nelle immagini dei servizi) | `apk upgrade` / `apt-get upgrade` completi nelle immagini; la CI continua a scansionare |
| Un'unica immagine per tutti i servizi | **Un'immagine per servizio**, multi-stage, con solo le dipendenze che usa; generate da un unico modello (`tools/build_service_images.py`) |
| L'immagine del frontend non si costruiva (`nginx-unprivileged` inesistente; conflitto sull'uid) | Alpine con nginx e utente numerico 101; verificata la costruzione e la scansione |
| Collezioni Postman e backlog Excel non allineati con i generatori | La CI rigenera tutto e fallisce a ogni differenza |
| Dipendenza di build `setuptools>=70` non fissata | Fissata a una versione esatta |

## 19. Qualità del codice e della documentazione

| Problema | Come è stato risolto |
| --- | --- |
| Moduli che mescolavano responsabilità (nel db-manager un solo modulo gestiva squadre, revoche, storico e risultati) | Separati per proprietario: `team_*`, `encounter_*`, `auth_routes`, `revocation_cleanup`: un solo motivo per cambiare ciascuno |
| Codice ripetuto negli endpoint | Decoratori condivisi: `require_jwt`, `with_json_body`, `owned_resource`, `cacheable`, `retry_on_conflict`, `loopback_only` |
| Funzioni senza descrizione | Docstring in stile Javadoc su ogni funzione e classe pubblica, imposta da Ruff |
| OpenAPI incompleti o non validi (virgolette, parametri di percorso mancanti) | `gateway.yaml` completo; sei file generati; test di validità; audit di conformità sulle risposte reali |
| Documenti che citavano file inesistenti, valori sbagliati (token "1 ora" invece di 30 minuti) o una giustificazione errata sul database unico | Corretti; un controllo automatico verifica i nomi di file citati; il riferimento dei moduli è generato dal codice |
| Il README non mostrava cosa aspettarsi | Aggiunti l'output reale di ogni passo, come leggere un incontro, come seguire una richiesta nei log e i risultati attesi dei test |

## 20. Un server PostgreSQL per ogni proprietario dei dati

Prima c'era un solo server condiviso (schemi e ruoli separati), perché il requisito US-25 chiede che risultato,
premio ed esperienza siano salvati **insieme o per niente** e con un server solo basta una transazione. Quel
limite è stato rimosso: ora ogni servizio proprietario di dati (auth, players, monsters, teams, encounters) ha
il proprio server, con volume, certificato, password e ruolo propri. Il prezzo è che il risultato di un
incontro attraversa due server (giocatori e incontri), quindi serve una **transazione distribuita**:

1. **Fase 1.** Sul server dei giocatori si applicano premio ed esperienza e si esegue `PREPARE TRANSACTION`:
   il server promette di poter confermare.
2. **Decisione.** Sul server degli incontri si scrive la riga dell'incontro, che porta l'identificativo della
   transazione preparata. Se questa scrittura riesce, il risultato è stato deciso.
3. **Fase 2.** Si esegue `COMMIT PREPARED`. Se qualcosa si ferma prima, `in_doubt_recovery.py` (un thread di
   recupero) cerca la riga: presente significa conferma, assente significa annulla. Solo il server dei
   giocatori consente transazioni preparate.

Conseguenze: nessuna chiave esterna può attraversare i server (la verifica dei riferimenti passa al
db-manager); una scrittura generica può toccare un solo server; il guasto di un archivio non ferma gli altri
quattro. Il db-manager resta un unico componente da cui passano tutti i servizi: la sua disponibilità è la
dipendenza condivisa che rimane. Le prove sono in `test_two_phase_commit_live` e `test_db_isolation_live`.

---

# Parte E - Come è organizzato il codice e come si verifica

## 21. L'organizzazione

**Un modulo, un motivo per cambiare.** I moduli sono piccoli (il più grande ha circa 160 righe) e hanno un nome
che dice a cosa servono. Gli stessi livelli si ripetono in ogni servizio:

| Livello | Esempio | Regola |
| --- | --- | --- |
| Rotte | `services/encounters/app.py` | Leggere la richiesta, chiamare, rispondere; nessuna regola e nessun SQL |
| Regole | `encounter_rules.py`, `team_rules.py` | Funzioni pure, senza input/output, testate |
| Flusso | `encounter_resolution.py`, `team_store.py` | Coordina le chiamate ad altri servizi e al database |
| Condiviso | `common/ase_common/*` | Un modulo per ogni aspetto trasversale |
| Persistenza | `services/db_manager/dbmanager/*` | `access_policy.py` (i permessi) e quattro sottopacchetti: `routes/`, `operations/`, `storage/`, `crypto/` |

```
common/ase_common/   libreria condivisa
services/<nome>/     un servizio: rotte, regole, flusso, Dockerfile (generato)
services/db_manager/dbmanager/   il pacchetto di persistenza: access_policy.py + routes/ operations/ storage/ crypto/
init/                il job di primo avvio
db/                  schema, permessi generati, immagine del database
docker/              la configurazione unica di gunicorn
frontend/            il client statico (Dockerfile proprio)
docs/                OpenAPI, Postman, backlog, note di progetto e sicurezza
tests/unit/<componente>/  test unitari, una cartella per servizio (+ common, init, project)
tests/frontend/      i test Node del frontend; tests/integration/ i test sul sistema avviato
tests/locust/        i test di carico; tests/api/ il generatore delle collezioni Postman
tools/               generatori e script di audit
```

**File generati** (non si modificano a mano): i file OpenAPI dei servizi, i `Dockerfile` e i
`requirements.txt` dei servizi, `db/access/<proprietario>.sql`, le collezioni Postman, il backlog e il riferimento dei
moduli. La CI li rigenera e fallisce a ogni differenza, così documentazione e codice non possono divergere.

**Assunzioni sul client.** Le regole stanno nel backend; il client (`frontend/`) mostra solo ciò che l'API risponde.
Assume che: (1) tutte le chiamate vadano al gateway (`API_BASE` in `frontend/api.js`) e che il certificato
autofirmato sia stato accettato una volta; (2) il token di accesso stia in `sessionStorage` (solo quella scheda),
venga inviato come `Authorization: Bearer`, duri 30 minuti dall'accesso (`JWT_TTL_SECONDS`: durata fissa, non timer di inattività) e sia cancellato a un 401 (con ritorno immediato alla schermata di accesso) e revocato sul server al logout; il client non
legge mai il contenuto del token; (3) la scheda di un mostro unisca i dettagli e l'immagine
(`/monsters/{id}/image`); l'anteprima dell'avversario mostra un modello di `/encounters`, che contiene già il mostro
selvatico; dopo un
incontro il client ricarica profilo e storico invece di calcolare XP, livello o collezione; (4) i controlli dei moduli
servano solo a mostrare l'errore sotto il campo: il server ricontrolla tutto e la pagina mostra la sua risposta
`{"error", "message"}`; (5) nulla sia deciso nella pagina: validità del team, livelli e risultato vengono dall'API e
lo storico è sfogliato con il cursore del server, 5 o 10 voci alla volta.

## 22. Come si verifica

**Versioni di Docker.** Basta Docker Engine 20.10 o successivo con Docker Compose v2 (2.12 o
successivo): tutta la suite è stata eseguita su Engine 20.10.24 + Compose 2.12.2, Engine 24.0.9 +
Compose 2.20.2 ed Engine 29 + Compose 5.6, sia con BuildKit sia con il builder classico. Per questo il
Compose non usa `volume.subpath` (richiederebbe Engine 26+): i segreti stanno in un volume per servizio,
riempito dal job `init`, e ogni servizio monta solo il proprio, in sola lettura. I Dockerfile non usano
sintassi riservata a BuildKit e `.gitattributes` mantiene i fine riga Unix anche su Windows. Il README
ha una tabella "If it does not start" con gli errori più comuni e la loro soluzione.

Oltre ai test elencati sotto, due suite controllano il sistema nel suo insieme senza bisogno dello stack:

* `tests/unit/project/test_specification.py` carica le vere app Flask e sostituisce la rete con dei finti:
  ogni rotta servita è documentata nell'OpenAPI (e viceversa); senza token ogni endpoint risponde
  `401`, senza identità di servizio le rotte interne rispondono `403`; un body che non è un oggetto
  JSON è un `400` prima di qualsiasi accesso al database; con il database o un servizio pari giù, o
  senza dati, nessun endpoint risponde `500` ma solo uno stato documentato o `502`/`503`/`504`; i
  limiti di frequenza documentati sono quelli applicati, e battaglie e duelli contano come incontri;
  ogni endpoint pubblico ha in Postman un test valido (2xx) e uno non valido (4xx); Locust usa solo
  il gateway e copre tutto il ciclo di gioco.
* `tests/unit/project/test_code_quality.py` controlla che non ci siano blocchi di codice copiati (6 righe o
  più), che ogni modulo, classe e funzione abbia la sua docstring, i limiti di dimensione, che i moduli
  delle regole siano funzioni pure e che SQL e `psycopg2` restino nel db-manager.

| Cosa | Comando | Risultato atteso |
| --- | --- | --- |
| Avviare tutto | `docker compose up` | tredici contenitori "healthy" in esecuzione; `init` termina da solo |
| Controllo di salute | `curl -k https://localhost:8443/health` | `{"status":"ok","version":"2026.12.15"}` |
| Test unitari | `python -m pytest -q` | 1062 passati, 155 saltati (servono lo stack) |
| Tutti i test con lo stack | `GATEWAY_URL=https://localhost:8443/api/v1 python -m pytest -q` | 996 passati |
| Test del frontend | `node --test tests/frontend/*.test.cjs` | 29 passati |
| Test di componente e integrazione | `newman run ...` (vedi README) | 0 asserzioni fallite |
| Conformità al contratto | `python tools/pentest/contract_audit.py` | 77 richieste, 0 problemi |
| Prestazioni | `locust -f tests/locust/locustfile.py --host https://localhost:8443` | nessun errore |

L'ultima verifica completa (su uno stack ricostruito da zero) ha dato: Ruff, bandit e pip-audit puliti;
996 test Python (891 senza stack); 11 test Node; contract audit 77/77; 13 esecuzioni Newman con 0 asserzioni
fallite; fuzzing del gateway (1128 richieste) e del db-manager (11179 richieste) con 0 errori 5xx; 158 prove black box superate; prove di concorrenza coerenti.

**Copertura misurata** del codice del prodotto (servizi, `ase_common`, `init`): 85% con i soli test unitari,
96% aggiungendo i test sul sistema avviato, Newman e gli script di audit (misurata dentro i container). Restano
soprattutto rami per un database o un servizio che si guasta in un istante preciso.

## 23. Limiti noti e cosa manca

* **Relazione finale in PDF**: non c'è ancora; serve il template del corso (questo documento ne è il materiale).
* **Nessuna user story mancante**: sono realizzate tutte, rosse, gialle e verdi.
* Il **db-manager** è ancora un solo componente da cui passano tutti i servizi (la sua disponibilità è l'ultima
  dipendenza condivisa), anche se i dati stanno su cinque server.
* Un token revocato è rifiutato ovunque entro 1 secondo (subito in auth e nel gateway); in quella finestra un
  token rubato funziona ancora negli altri servizi.
* I contatori dei limiti di richieste vivono nel processo del gateway; per più repliche servirebbe un archivio
  condiviso (ad esempio Redis).
* Tre passaggi di costruzione delle immagini (`apk upgrade`, `apt-get upgrade`, immagine del frontend) sono
  confermati dalla CI, non dall'ambiente di sviluppo in cui è stato scritto questo documento.
