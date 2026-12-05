package studio.instagram;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.autoconfigure.jackson.Jackson2ObjectMapperBuilderCustomizer;
import org.springframework.context.annotation.Bean;
import org.springframework.scheduling.annotation.EnableScheduling;

@EnableScheduling
@SpringBootApplication
public class StudioApplication {
    public static void main(String[] args) {
        SpringApplication.run(StudioApplication.class, args);
    }

    @Bean
    Jackson2ObjectMapperBuilderCustomizer workDraftImageJsonLimit() {
        return builder -> builder.postConfigurer(mapper -> {
            var factory = mapper.getFactory();
            factory.setStreamReadConstraints(factory.streamReadConstraints().rebuild()
                    .maxStringLength(WorkDrafts.MAX_DIRECT_UPLOAD_BASE64_LENGTH).build());
        });
    }
}
