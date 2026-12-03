package com.quanta.demo0.platform.web.controller;

import com.quanta.demo0.platform.oss.service.AliOssService;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.springframework.mock.web.MockMultipartFile;
import org.springframework.test.util.ReflectionTestUtils;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

import javax.imageio.ImageIO;
import java.awt.image.BufferedImage;
import java.io.ByteArrayOutputStream;
import java.nio.charset.StandardCharsets;
import java.util.Base64;

import static org.mockito.AdditionalMatchers.aryEq;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.argThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.multipart;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** 文件上传边界。文件名与 MIME 仅为用户提供的信息，对象存储中使用识别出的格式。 */
class CommonControllerUploadTest {
    private static final byte[] PNG = Base64.getDecoder().decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aGO8AAAAASUVORK5CYII=");
    private static final String UPLOADED_URL = "https://images.example.test/uploaded.png";

    private final AliOssService storage = mock(AliOssService.class);
    private MockMvc mvc;

    @BeforeEach
    void setUp() {
        CommonController controller = new CommonController();
        ReflectionTestUtils.setField(controller, "aliOssService", storage);
        mvc = MockMvcBuilders.standaloneSetup(controller).build();
    }

    @ParameterizedTest
    @CsvSource({"note.txt,image/png", "note.png,application/octet-stream"})
    void declarationsAloneDoNotMakePlainTextAnImage(String filename, String contentType) throws Exception {
        byte[] plainText = "ordinary text fixture".getBytes(StandardCharsets.UTF_8);
        mvc.perform(multipart("/common/upload").file(new MockMultipartFile("file", filename, contentType, plainText)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.code").value(400));
        verifyNoInteractions(storage);
    }

    @ParameterizedTest
    @CsvSource({"capture,application/octet-stream", "capture.jpg,image/jpeg"})
    void recognizedPngUsesItsActualFormatEvenWithMissingOrWrongMetadata(String filename, String contentType)
            throws Exception {
        when(storage.upload(any(), anyString())).thenReturn(UPLOADED_URL);
        mvc.perform(multipart("/common/upload").file(new MockMultipartFile("file", filename, contentType, PNG)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.code").value(200))
                .andExpect(jsonPath("$.data").value(UPLOADED_URL));
        verify(storage).upload(aryEq(PNG), argThat(name -> name.endsWith(".png")));
    }

    @Test
    void incompleteImageSignatureIsRejectedBeforeStorage() throws Exception {
        byte[] incompletePng = {(byte) 0x89, 'P', 'N', 'G', 0, 0, 0, 0};
        mvc.perform(multipart("/common/upload").file(
                        new MockMultipartFile("file", "capture", "application/octet-stream", incompletePng)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.code").value(400));
        verifyNoInteractions(storage);
    }

    @ParameterizedTest
    @CsvSource({"jpeg,jpg", "gif,gif", "bmp,bmp"})
    void acceptsOtherSupportedImagesWithGenericMimeType(String format, String extension) throws Exception {
        var output = new ByteArrayOutputStream();
        assertTrue(ImageIO.write(new BufferedImage(1, 1, BufferedImage.TYPE_INT_RGB), format, output));
        assertRecognizedImage(output.toByteArray(), extension);
    }

    @ParameterizedTest
    @CsvSource({
            "UklGRiQAAABXRUJQVlA4IBgAAAAwAQCdASoBAAEAAUAmJaQAA3AA/u4DAAA=",
            "UklGRh4AAABXRUJQVlA4TBEAAAAvAAAAAAdQspKVrP+BiOh/AAA="
    })
    void acceptsLossyAndLosslessWebp(String encodedImage) throws Exception {
        assertRecognizedImage(Base64.getDecoder().decode(encodedImage), "webp");
    }

    private void assertRecognizedImage(byte[] bytes, String extension) throws Exception {
        when(storage.upload(any(), anyString())).thenReturn(UPLOADED_URL);
        mvc.perform(multipart("/common/upload").file(
                        new MockMultipartFile("file", "capture", "application/octet-stream", bytes)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.code").value(200));
        verify(storage).upload(aryEq(bytes), argThat(name -> name.endsWith("." + extension)));
    }
}
