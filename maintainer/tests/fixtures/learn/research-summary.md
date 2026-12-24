# Kafka Event Streaming

## Basics

Programs often need to pass on what happened. Kafka keeps these events in a **topic**, which is an append-only log ([The log](https://docs.example.com/log)).

```bash
kafka-console-producer --topic demo --bootstrap-server http://localhost:9092
```

## Advanced usage

- Each partition is read by exactly one consumer of a group ([Consumer groups](https://docs.example.com/groups)).
- The lag of a group grows when its consumers are slower than the producers ([Lag](https://blog.example.com/lag)).
- One key that is used far more often than others overloads a single partition ([Hot keys](https://blog.example.com/keys_(hot))).

## Related research

Order holds inside one partition only, not over a whole topic (Trove · Streaming Book, p. 12). The [documentation of groups](https://docs.example.com/groups) says the same about the consumers of one group.

### Open questions

- How many partitions are too many?
