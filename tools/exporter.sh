#!/usr/bin/env bash
# Fabrique le dépôt public : liste blanche, refus des motifs interdits, tests, un seul commit.
# Usage : tools/exporter.sh <dossier de destination>. Rien n'est envoyé sur le réseau.
set -euo pipefail

# Motifs génériques (expressions étendues, casse ignorée). Ceux d'une installation (noms, adresses, clients) se lisent
# dans un fichier hors dépôt, une ligne par motif : motif <TAB> fichiers admis (ou -) <TAB> textes retirés avant recherche.
PRIVES=${KABOOM_MOTIFS_PRIVES:-$HOME/.config/kaboom/motifs-interdits.txt}
MOTIFS=(
  'co-authored-by:[[:space:]]*[a-z]'                      # signature ajoutée par un outil
  'generated (with|by) \['
  '[$]2[aby][$][0-9]{2}[$]'                               # empreinte de mot de passe
  '(^|[^[:alnum:]_.~}-])/(home|Users|srv)/[[:alnum:]_]'   # chemins absolus d'une machine
  '[a-z]:\\Users\\[[:alnum:]]'
)
COURRIELS='[[:alnum:]._%+-]+@[[:alnum:]-]+([.][[:alnum:]-]+)*[.][a-z]{2,}'
CONTACT='marius@sergent.dev'      # adresse de contact des licences
NOM='Marius Sergent'              # auteur et validateur du commit
COURRIEL='10097331+RiusmaX@users.noreply.github.com'

# Liste blanche (chemins ou motifs de noms, relatifs à la racine)
BLANCHE=(app static exemples 'deploy/*.exemple' docs tests bench
  tools/make_qr.py tools/captures.py tools/exporter.sh
  README.md LICENSE 'AUTORISATION-*.md' LICENCE-COMMERCIALE.md NOTICE.md CHANGELOG.md .github)
# Retirés : fichiers produits ou propres à une installation. Seuls partent le thème d'exemple et les icônes neutres.
EXCLUS='^static/qr/|(^|/)(__pycache__|data)/|[.]pyc$|^quiz[.]toml$|^quizzes/'
exclu() {
  [[ "$1" =~ $EXCLUS ]] && return 0
  case "$1" in
    static/themes/exemple.css | static/icone*) return 1 ;;
    static/themes/* | static/*.png) return 0 ;;
  esac
  return 1
}

refus() { printf 'REFUS : %s\n' "$*" >&2; exit 1; }

[ $# -eq 1 ] || refus "usage : $0 <dossier de destination>"
SOURCE=$(cd "$(dirname "$0")/.." && pwd -P)
DEST=$(realpath -m "$1")
case "$DEST/" in "$SOURCE/"*) refus "la destination est dans la source" ;; esac
case "$SOURCE/" in "$DEST/"*) refus "la source est dans la destination" ;; esac
# On ne recrée qu'un dossier vide ou un export précédent.
if [ -e "$DEST" ] && [ -n "$(ls -A "$DEST")" ]; then
  [ "$(git --git-dir="$DEST/.git" log --format=%s 2>/dev/null)" = "Kaboom 1.0.0" ] ||
    refus "$DEST existe et n'est pas un export précédent"
fi
rm -rf -- "$DEST"

TRAVAIL=$(mktemp -d)
trap 'rm -rf -- "$TRAVAIL"' EXIT
SORTIE="$TRAVAIL/export"
mkdir -p "$SORTIE"

# Dans un dépôt git, seuls les fichiers suivis partent ; sinon, tout ce que couvre la liste blanche.
cd "$SOURCE"
if [ -e .git ]; then
  git ls-files -- "${BLANCHE[@]}" > "$TRAVAIL/liste"
else
  # shellcheck disable=SC2068  # les motifs de la liste doivent se développer
  find ${BLANCHE[@]} \( -type f -o -type l \) > "$TRAVAIL/liste"
fi
while IFS= read -r f; do
  exclu "$f" && continue
  [ ! -L "$f" ] || refus "lien symbolique : $f"
  cp --parents -- "$f" "$SORTIE/"
done < "$TRAVAIL/liste"
printf '%s\n' '/data/' '/quizzes/' '/quiz.toml' '__pycache__/' '/static/qr/' > "$SORTIE/.gitignore"

# Noms des quiz et des QR codes de la source : interdits partout (sauf s'ils nomment aussi un exemple).
NOMS=()
for f in "$SOURCE"/quizzes/*.json "$SOURCE"/static/qr/*.svg; do
  [ -e "$f" ] || continue
  n=${f##*/}; n=${n%.*}
  [ -e "$SOURCE/exemples/quizzes/$n.json" ] || [ -e "$SOURCE/bench/quizzes/$n.json" ] ||
    NOMS+=("$(printf '%s' "$n" | sed 's/[][\.*^$+?(){}|]/\\&/g')")
done

# Copie de lecture : les fichiers contenant des octets nuls reçoivent en plus leur décodage UTF-16.
MIROIR="$TRAVAIL/miroir"
python3 -I - "$SORTIE" "$MIROIR" <<'PY'
import pathlib, sys
source, miroir = map(pathlib.Path, sys.argv[1:])
for p in source.rglob("*"):
    if p.is_file():
        d = p.read_bytes()
        if b"\0" in d:
            d += b"".join(b"\n" + d[i:].decode(c, "ignore").encode() for c in ("utf-16-le", "utf-16-be") for i in (0, 1))
        cible = miroir / p.relative_to(source)
        cible.parent.mkdir(parents=True, exist_ok=True)
        cible.write_bytes(d)
PY

cd "$MIROIR"
ECHEC=0
signaler() { # $1 : motif ; lit des lignes « fichier:ligne:texte »
  local trouve
  trouve=$(tr -d '\0' | cut -c1-200)
  [ -z "$trouve" ] && return 0
  printf 'REFUS : motif %s\n%s\n' "$1" "$trouve" >&2
  ECHEC=1
}
# Les lignes du paragraphe « Licence » du README sont repérées « README.md#Licence ».
SECTION=$(awk '/^## /{l = ($0 == "## Licence")} l {printf "s/^README[.]md:%d:/README.md#Licence:%d:/;", NR, NR}' README.md)
# grep rend 1 quand il ne trouve rien ; au-delà (motif mal écrit), l'export s'arrête.
chercher() { { grep -rnaHiE -e "$1" . || [ $? -eq 1 ]; } | tr -d '\0' | sed 's|^\./||' | sed "$SECTION"; }
noms_de_fichiers() { find . -type f | sed 's|^\./||' | { grep -iE -e "$1" || true; }; }
examiner() { # $1 : motif ; $2 : fichiers admis ; $3 : textes retirés avant recherche
  local trouve noms
  trouve=$(chercher "$1") || refus "recherche impossible : $1"
  [ "$2" = - ] || trouve=$(printf '%s' "$trouve" | grep -avE -e "($2)(:|\$)" || true)
  [ -z "$3" ] || trouve=$(printf '%s' "$trouve" | sed -E "s#$3##g" | grep -aiE -e "$1" || true)
  signaler "$1" <<<"$trouve"
  noms=$(noms_de_fichiers "$1")
  [ "$2" = - ] || noms=$(printf '%s' "$noms" | grep -vE -e "($2)(:|\$)" || true)
  signaler "$1 (nom de fichier)" <<<"$noms"
}

for m in "${MOTIFS[@]}"; do examiner "$m" - ''; done
if [ -f "$PRIVES" ]; then
  while IFS=$'\t' read -r motif admis retires <&3 || [ -n "$motif" ]; do
    case "$motif" in '' | '#'*) continue ;; esac
    examiner "$motif" "${admis:--}" "${retires:-}"
  done 3< "$PRIVES"
else
  printf 'AVERTISSEMENT : %s absent, seuls les motifs génériques sont cherchés.\n' "$PRIVES" >&2
fi
for n in "${NOMS[@]}"; do examiner "(^|[^[:alnum:]_-])$n(\$|[^[:alnum:]_-])" - ''; done
# Adresses électroniques : seules passent le contact, l'adresse du commit et les domaines d'exemple.
ADMIS=":(${CONTACT//./[.]}|${COURRIEL//+/[+]}|[^:@]+@([a-z0-9-]+[.])?(example|exemple)[.][a-z]+)\$"
adresses=$({ grep -rnaoiHE -e "$COURRIELS" . || true; } | sed 's|^\./||' | { grep -viE -e "$ADMIS" || true; })
signaler 'adresse électronique' <<<"$adresses"
cd "$SORTIE"

# Un quiz avec son code d'écran n'est admis que dans les exemples.
signaler 'champ "code" dans un quiz' < <(find . -name '*.json' ! -path './exemples/*' -exec \
  awk 'FNR==1{q=0; c=""} /"questions"/{q=1} /"code"[[:space:]]*:/{c=FILENAME ":" FNR ":" $0} ENDFILE{if (q && c != "") print c}' {} +)

# Images : un PNG ne porte que les blocs utiles à son affichage.
signaler "métadonnées d'image" < <(python3 -I - <<'PY'
import pathlib, struct
for p in sorted(pathlib.Path(".").rglob("*")):
    ext = p.suffix.lower()
    if ext in (".jpg", ".jpeg", ".gif", ".webp"):
        print(f"{p}: format non prévu")
    elif ext == ".svg" and b"<metadata" in p.read_bytes():
        print(f"{p}: bloc metadata")
    elif ext == ".png":
        d, i = p.read_bytes(), 8
        while i + 8 <= len(d):
            n, t = struct.unpack(">I4s", d[i:i + 8])
            if t not in (b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"gAMA", b"cHRM", b"sRGB", b"pHYs"):
                print(f"{p}: bloc {t.decode('latin-1')}")
            i += 12 + n
            if t == b"IEND":
                break
        if i != len(d):
            print(f"{p}: données hors blocs")
PY
)
[ "$ECHEC" -eq 0 ] || exit 1

# Les tests passent avec les seuls fichiers exportés.
KABOOM_EXPORT=1 PYTHONDONTWRITEBYTECODE=1 QUIZ_TEST_DIR="$TRAVAIL/tests" \
  python3 -m unittest discover -s tests || refus "tests en échec dans l'export"

g() { git -c core.hooksPath=/dev/null -c core.excludesFile=/dev/null -c commit.gpgsign=false "$@"; }
g init -q --template= -b main
g add -A
GIT_AUTHOR_NAME="$NOM" GIT_AUTHOR_EMAIL="$COURRIEL" GIT_COMMITTER_NAME="$NOM" GIT_COMMITTER_EMAIL="$COURRIEL" \
  g commit -q -m 'Kaboom 1.0.0'

mkdir -p "$(dirname "$DEST")"
cd /
mv -- "$SORTIE" "$DEST"
printf 'Export prêt : %s (%s fichiers)\n' "$DEST" "$(git --git-dir="$DEST/.git" ls-files | wc -l)"
