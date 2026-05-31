#!/usr/bin/env bash
# Starts HDFS NameNode and DataNode in pseudo-distributed mode (no SSH required).

export JAVA_HOME=/opt/homebrew/opt/openjdk@17/libexec/openjdk.jdk/Contents/Home
export HADOOP_HOME=/opt/homebrew/opt/hadoop/libexec
export HADOOP_CONF_DIR=$HADOOP_HOME/etc/hadoop
export PATH=/opt/homebrew/opt/hadoop/bin:$HADOOP_HOME/bin:$JAVA_HOME/bin:$PATH

NAMENODE_LOG=/opt/homebrew/var/hadoop/hadoop-$(whoami)-namenode-*.log
DATANODE_LOG=/opt/homebrew/var/hadoop/hadoop-$(whoami)-datanode-*.log

if pgrep -f "proc_namenode" > /dev/null; then
  echo "NameNode already running."
else
  echo "Starting NameNode..."
  $HADOOP_HOME/bin/hdfs --daemon start namenode
  echo "  log: $NAMENODE_LOG"
fi

if pgrep -f "proc_datanode" > /dev/null; then
  echo "DataNode already running."
else
  echo "Starting DataNode..."
  $HADOOP_HOME/bin/hdfs --daemon start datanode
  echo "  log: $DATANODE_LOG"
fi

sleep 3
echo ""
echo "HDFS status:"
$HADOOP_HOME/bin/hdfs dfsadmin -report 2>&1 | head -20
echo ""
echo "Web UI: http://localhost:9870"
