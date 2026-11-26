package studio.instagram;

import org.springframework.http.HttpStatus;

class StudioError extends RuntimeException {
    final HttpStatus status;
    final String code;

    StudioError(HttpStatus status, String code) {
        super(code);
        this.status = status;
        this.code = code;
    }
}
