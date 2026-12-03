package com.quanta.demo0.platform.web.controller;

import com.quanta.demo0.platform.security.annotation.RateLimit;
import com.quanta.demo0.platform.common.result.Result;
import com.quanta.demo0.platform.oss.service.AliOssService;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;

import java.io.IOException;
import java.util.Arrays;
import java.util.UUID;

@RestController
@RequestMapping("/common")
@Slf4j
public class CommonController {

    private static final byte[] PNG_SIGNATURE = {(byte) 0x89, 'P', 'N', 'G', '\r', '\n', 0x1A, '\n'};

    @Autowired
    private AliOssService aliOssService;

    /**
     * 文件上传接口
     *
     * @return
     */
    @RateLimit(
            scene = "file-upload",
            limit = 10,
            windowSeconds = 60,
            multiDimension = true
    )
    @PostMapping("/upload")
    public Result<String> upload(MultipartFile file) {
        log.info("文件上传：{}", file);
        if (file == null || file.isEmpty()) {
            log.warn("文件上传失败：文件为空");
            return Result.error("文件为空");
        }
        if (file.getSize() > 10 * 1024 * 1024) {
            log.warn("文件上传失败：文件大小超过限制, size={} bytes", file.getSize());
            return Result.error("文件大小超过10MB");
        }

        try {
            byte[] bytes = file.getBytes();
            String extension = extensionFromMagicBytes(bytes);
            if (extension == null) {
                log.warn("文件上传失败：文件类型校验不通过, filename={}, contentType={}",
                        file.getOriginalFilename(), file.getContentType());
                return Result.error("文件类型错误");
            }
            String newName = UUID.randomUUID().toString() + extension;
            String filePath = aliOssService.upload(bytes, newName);
            log.info("文件上传成功：filename={}, objectName={}", file.getOriginalFilename(), newName);
            return Result.success(filePath);
        } catch (IOException e) {
            log.error("文件读取失败", e);
            return Result.error("文件上传失败");
        } catch (RuntimeException e) {
            log.error("OSS 上传失败", e);
            return Result.error("文件上传失败，请稍后重试");
        }
    }

    /** 依据文件头确定允许的图片格式，兼容小程序发送的通用 MIME 类型。 */
    private static String extensionFromMagicBytes(byte[] bytes) {
        if (bytes.length < 4) {
            return null;
        }
        int b0 = bytes[0] & 0xFF;
        int b1 = bytes[1] & 0xFF;
        int b2 = bytes[2] & 0xFF;
        if (b0 == 0xFF && b1 == 0xD8 && b2 == 0xFF) {
            return ".jpg";
        }
        if (bytes.length > PNG_SIGNATURE.length
                && Arrays.equals(bytes, 0, PNG_SIGNATURE.length, PNG_SIGNATURE, 0, PNG_SIGNATURE.length)) {
            return ".png";
        }
        if (bytes.length >= 13 && bytes[0] == 'G' && bytes[1] == 'I' && bytes[2] == 'F'
                && bytes[3] == '8' && (bytes[4] == '7' || bytes[4] == '9') && bytes[5] == 'a') {
            return ".gif";
        }
        if (bytes.length >= 14 && bytes[0] == 'B' && bytes[1] == 'M') {
            return ".bmp";
        }
        if (bytes.length >= 20
                && bytes[0] == 'R' && bytes[1] == 'I' && bytes[2] == 'F' && bytes[3] == 'F'
                && bytes[8] == 'W' && bytes[9] == 'E' && bytes[10] == 'B' && bytes[11] == 'P'
                && bytes[12] == 'V' && bytes[13] == 'P' && bytes[14] == '8'
                && (bytes[15] == ' ' || bytes[15] == 'L' || bytes[15] == 'X')) {
            return ".webp";
        }
        return null;
    }

}
