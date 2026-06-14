#!/bin/bash
# Ensure the ivy cache volume is owned by the spark user before starting.
chown -R spark:spark /home/spark/.ivy2
exec gosu spark "$@"
