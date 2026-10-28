# Raft consensus

## Why consensus

A replicated log keeps several servers in agreement on the same sequence of commands. If every server applies the same commands in the same order, every server ends in the same state. Raft was designed to be easier to understand than Paxos while giving the same guarantees.

## Leader election

Raft elects one leader per term. A follower that hears nothing from a leader for an election timeout becomes a candidate and asks the others for votes. Election timeouts are randomised, typically between 150 and 300 milliseconds, so that split votes are rare. A candidate needs votes from a majority of the cluster to win.

## Log replication

The leader appends each command to its log and sends it to followers in AppendEntries messages. An entry is committed once a majority of servers have stored it. Only committed entries are applied to the state machine.

## Safety

A candidate cannot win unless its log is at least as up to date as the logs of a majority. This rule means a new leader always holds every committed entry. A five-server cluster survives two failed servers; a three-server cluster survives one.
