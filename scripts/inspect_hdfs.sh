#!/usr/bin/env bash
# Browse and inspect the raw TripAdvisor data in HDFS.
# Usage:
#   ./inspect_hdfs.sh              — list files and show first 5 rows of each CSV
#   ./inspect_hdfs.sh head 20      — show first N rows of all CSVs
#   ./inspect_hdfs.sh schema       — print column headers only

export JAVA_HOME=/opt/homebrew/opt/openjdk@17/libexec/openjdk.jdk/Contents/Home
export HADOOP_HOME=/opt/homebrew/opt/hadoop/libexec
export HADOOP_CONF_DIR=$HADOOP_HOME/etc/hadoop
export PATH=/opt/homebrew/opt/hadoop/bin:$HADOOP_HOME/bin:$JAVA_HOME/bin:$PATH

HDFS_DIR="/data/raw/tripadvisor"
CMD="${1:-head}"
LINES="${2:-5}"

echo "=== HDFS: $HDFS_DIR ==="
hdfs dfs -ls "$HDFS_DIR"
echo ""

for f in $(hdfs dfs -ls "$HDFS_DIR" | awk '{print $NF}' | grep "\.csv$"); do
  echo "──────────────────────────────────────────"
  echo "File: $f"
  size=$(hdfs dfs -du -h "$f" | awk '{print $1, $2}')
  echo "Size: $size"
  echo ""

  if [ "$CMD" = "schema" ]; then
    echo "Columns:"
    hdfs dfs -cat "$f" | head -1 | tr ',' '\n' | nl
  else
    echo "First $LINES rows:"
    hdfs dfs -cat "$f" | head -"$LINES"
  fi
  echo ""
done
