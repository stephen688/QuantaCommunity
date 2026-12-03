package com.quanta.demo0.user.mq.config;

import org.springframework.amqp.core.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

/** 用户域账号同步拓扑。首投走 Outbox，暂时故障延迟重试，终止失败进入死信。 */
@Configuration
public class UserAccessSyncMQConfig {
    public static final String ROUTING_KEY = "user.access.sync";
    public static final String EXCHANGE = ROUTING_KEY + ".exchange";
    public static final String QUEUE = ROUTING_KEY + ".queue";
    public static final String LISTENER = "user-access-sync";
    public static final String RETRY_ROUTING_KEY = ROUTING_KEY + ".retry";
    public static final String RETRY_EXCHANGE = RETRY_ROUTING_KEY + ".exchange";
    public static final String RETRY_QUEUE = RETRY_ROUTING_KEY + ".queue";
    public static final String DEAD_ROUTING_KEY = ROUTING_KEY + ".dlx";
    public static final String DEAD_EXCHANGE = DEAD_ROUTING_KEY + ".exchange";
    public static final String DEAD_QUEUE = DEAD_ROUTING_KEY + ".queue";
    public static final String RETRY_DELAY = "${quanta.user-access-sync.retry-delay-ms:60000}";

    /** 重试队列到期重新投到主队列，主队列的拒绝消息进入专用死信。 */
    @Bean
    public Declarables userAccessSyncTopology(@Value(RETRY_DELAY) int delayMs) {
        Queue main = QueueBuilder.durable(QUEUE)
                .deadLetterExchange(DEAD_EXCHANGE).deadLetterRoutingKey(DEAD_ROUTING_KEY).build();
        Queue retry = QueueBuilder.durable(RETRY_QUEUE).ttl(delayMs)
                .deadLetterExchange(EXCHANGE).deadLetterRoutingKey(ROUTING_KEY).build();
        Queue dead = QueueBuilder.durable(DEAD_QUEUE).build();
        DirectExchange exchange = new DirectExchange(EXCHANGE);
        DirectExchange retryExchange = new DirectExchange(RETRY_EXCHANGE);
        DirectExchange deadExchange = new DirectExchange(DEAD_EXCHANGE);
        return new Declarables(main, retry, dead, exchange, retryExchange, deadExchange,
                BindingBuilder.bind(main).to(exchange).with(ROUTING_KEY),
                BindingBuilder.bind(retry).to(retryExchange).with(RETRY_ROUTING_KEY),
                BindingBuilder.bind(dead).to(deadExchange).with(DEAD_ROUTING_KEY));
    }
}
