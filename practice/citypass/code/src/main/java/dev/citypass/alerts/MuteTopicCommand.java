package dev.citypass.alerts;

/** Mutes a topic. Undo unmutes it, unless it was already muted before (then undo leaves it muted). */
public final class MuteTopicCommand implements AlertCommand {

    private final EventBus bus;
    private final String topic;
    private boolean wasMuted;

    public MuteTopicCommand(EventBus bus, String topic) {
        this.bus = bus;
        this.topic = topic;
    }

    @Override
    public void execute() {
        wasMuted = bus.isMuted(topic);
        bus.mute(topic);
    }

    @Override
    public void undo() {
        if (!wasMuted) {
            bus.unmute(topic);
        }
    }

    @Override
    public String describe() {
        return "mute " + topic;
    }
}
