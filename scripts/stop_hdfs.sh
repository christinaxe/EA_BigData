#!/usr/bin/env bash
# Stops HDFS NameNode and DataNode.

export JAVA_HOME=/opt/homebrew/opt/openjdk@17/libexec/openjdk.jdk/Contents/Home
export HADOOP_HOME=/opt/homebrew/opt/hadoop/libexec
export HADOOP_CONF_DIR=$HADOOP_HOME/etc/hadoop
export PATH=/opt/homebrew/opt/hadoop/bin:$HADOOP_HOME/bin:$JAVA_HOME/bin:$PATH

echo "Stopping DataNode..."
$HADOOP_HOME/bin/hdfs --daemon stop datanode

echo "Stopping NameNode..."
$HADOOP_HOME/bin/hdfs --daemon stop namenode

echo "Done."
