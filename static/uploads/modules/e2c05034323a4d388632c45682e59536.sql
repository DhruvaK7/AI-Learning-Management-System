-- phpMyAdmin SQL Dump
-- version 5.2.1
-- https://www.phpmyadmin.net/
--
-- Host: 127.0.0.1
-- Generation Time: Jul 06, 2025 at 06:43 AM
-- Server version: 10.4.32-MariaDB
-- PHP Version: 8.2.12

SET SQL_MODE = "NO_AUTO_VALUE_ON_ZERO";
START TRANSACTION;
SET time_zone = "+00:00";


/*!40101 SET @OLD_CHARACTER_SET_CLIENT=@@CHARACTER_SET_CLIENT */;
/*!40101 SET @OLD_CHARACTER_SET_RESULTS=@@CHARACTER_SET_RESULTS */;
/*!40101 SET @OLD_COLLATION_CONNECTION=@@COLLATION_CONNECTION */;
/*!40101 SET NAMES utf8mb4 */;

--
-- Database: `lms`
--

-- --------------------------------------------------------

--
-- Table structure for table `assignments`
--

CREATE TABLE `assignments` (
  `id` int(11) NOT NULL,
  `course_id` int(11) NOT NULL,
  `title` varchar(255) NOT NULL,
  `description` text DEFAULT NULL,
  `due_date` date DEFAULT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

--
-- Dumping data for table `assignments`
--

INSERT INTO `assignments` (`id`, `course_id`, `title`, `description`, `due_date`) VALUES
(3, 5, 'Chapter 1', 'Commbank', '2025-07-08'),
(4, 5, 'Maths', 'Do it', '2025-07-01'),
(5, 3, 'Week 1', 'Questions', '2025-07-04'),
(6, 11, 'Week 5 Assignment - Homes', 'Homework', '2025-07-06');

-- --------------------------------------------------------

--
-- Table structure for table `assignment_files`
--

CREATE TABLE `assignment_files` (
  `id` int(11) NOT NULL,
  `assignment_id` int(11) NOT NULL,
  `file_url` varchar(255) NOT NULL,
  `file_type` varchar(50) DEFAULT NULL,
  `original_filename` varchar(255) DEFAULT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

--
-- Dumping data for table `assignment_files`
--

INSERT INTO `assignment_files` (`id`, `assignment_id`, `file_url`, `file_type`, `original_filename`) VALUES
(4, 4, 'static/uploads/modules\\d3a20f0200a241f1995f4b488d2474b7.pdf', 'pdf', 'e50072b1a9ff4ed0be8132b8ab811eed.pdf'),
(5, 5, 'static/uploads/modules\\7ec57cc27c6747fcb1cecf411c43ceb5.pdf', 'pdf', 'e50072b1a9ff4ed0be8132b8ab811eed.pdf'),
(6, 3, 'static/uploads/modules\\aa5b98a604c44bf3bdf90a1390efd9bd.pdf', 'pdf', 'invoice_GFNqpDBLCvFbaYoAbCyF.pdf'),
(7, 3, 'static/uploads/modules\\4ec71d7cd22c45ada02e8c159106854a.pdf', 'pdf', 'invoice_GFNqpDBLCvFbaYoAbCyF.pdf'),
(8, 4, 'static/uploads/modules\\09b96ca5334a4bf7bc19b54eaeb00187.pdf', 'pdf', 'invoice_GFNqpDBLCvFbaYoAbCyF.pdf'),
(9, 6, 'static/uploads/modules\\450392101f1a45df93a83c07011d77af.pdf', 'pdf', 'Housing_Affordability_Crisis_Infographic.pdf');

-- --------------------------------------------------------

--
-- Table structure for table `classes`
--

CREATE TABLE `classes` (
  `id` int(11) NOT NULL,
  `course_id` int(11) NOT NULL,
  `title` varchar(255) NOT NULL,
  `description` text DEFAULT NULL,
  `start_time` datetime NOT NULL,
  `end_time` datetime NOT NULL,
  `meeting_link` varchar(512) DEFAULT NULL,
  `created_at` datetime NOT NULL DEFAULT current_timestamp(),
  `updated_at` datetime NOT NULL DEFAULT current_timestamp() ON UPDATE current_timestamp()
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

--
-- Dumping data for table `classes`
--

INSERT INTO `classes` (`id`, `course_id`, `title`, `description`, `start_time`, `end_time`, `meeting_link`, `created_at`, `updated_at`) VALUES
(1, 3, 'Wednesday - Chemistry Meeting', '', '2025-07-09 18:00:00', '2025-07-09 19:00:00', 'https://nexunoaiservicesgym.com/', '2025-07-05 13:57:53', '2025-07-05 13:57:53');

-- --------------------------------------------------------

--
-- Table structure for table `courses`
--

CREATE TABLE `courses` (
  `id` int(11) NOT NULL,
  `name` varchar(255) NOT NULL,
  `tutor_email` varchar(255) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

--
-- Dumping data for table `courses`
--

INSERT INTO `courses` (`id`, `name`, `tutor_email`) VALUES
(3, 'Maths', 'tutor@nexuno.com'),
(4, 'Science', 'tutor@nexuno.com'),
(5, 'Cars', 'tutor@nexuno.com'),
(11, 'PRINCE2 Agile Project Management Foundation', 'tutor@nexuno.com');

-- --------------------------------------------------------

--
-- Table structure for table `course_enrollments`
--

CREATE TABLE `course_enrollments` (
  `id` int(11) NOT NULL,
  `course_id` int(11) NOT NULL,
  `student_email` varchar(255) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

--
-- Dumping data for table `course_enrollments`
--

INSERT INTO `course_enrollments` (`id`, `course_id`, `student_email`) VALUES
(1, 3, 'student@nexuno.com'),
(3, 5, 'bob@example.com'),
(4, 5, 'alice@example.com'),
(7, 4, 'alice@example.com'),
(8, 5, 'student@nexuno.com'),
(9, 4, 'student@nexuno.com'),
(10, 5, 'aditariq111@gmail.com'),
(11, 3, 'bob@example.com'),
(12, 3, 'dhruvakaluvakolanu7@gmail.com'),
(13, 11, 'student@nexuno.com');

-- --------------------------------------------------------

--
-- Table structure for table `discussion_posts`
--

CREATE TABLE `discussion_posts` (
  `id` int(11) NOT NULL,
  `course_id` int(11) DEFAULT NULL,
  `author_email` varchar(255) DEFAULT NULL,
  `message` text NOT NULL,
  `created_at` datetime DEFAULT current_timestamp(),
  `is_muted` tinyint(1) DEFAULT 0
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

-- --------------------------------------------------------

--
-- Table structure for table `modules`
--

CREATE TABLE `modules` (
  `id` int(11) NOT NULL,
  `course_id` int(11) NOT NULL,
  `week_number` int(11) NOT NULL,
  `file_url` text DEFAULT NULL,
  `file_type` varchar(50) DEFAULT NULL,
  `description` text DEFAULT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

--
-- Dumping data for table `modules`
--

INSERT INTO `modules` (`id`, `course_id`, `week_number`, `file_url`, `file_type`, `description`) VALUES
(1, 5, 1, 'static/uploads/modules\\acff39c1ff6b415180f0f0db62212a91.pdf', 'pdf', 'Functions'),
(2, 5, 2, 'static/uploads/modules\\af27f9cd661f4a73b8505ffa3869471c.pdf', 'pdf', 'Biosciences'),
(3, 3, 1, NULL, NULL, 'Functions'),
(4, 3, 2, NULL, NULL, 'Probability'),
(5, 4, 5, NULL, NULL, 'Physics'),
(7, 11, 1, NULL, NULL, 'PRINCE2 Foundation Principles');

-- --------------------------------------------------------

--
-- Table structure for table `module_files`
--

CREATE TABLE `module_files` (
  `id` int(11) NOT NULL,
  `module_id` int(11) NOT NULL,
  `file_url` text NOT NULL,
  `file_type` varchar(50) DEFAULT NULL,
  `original_filename` varchar(255) DEFAULT NULL,
  `uploaded_at` datetime DEFAULT current_timestamp()
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

--
-- Dumping data for table `module_files`
--

INSERT INTO `module_files` (`id`, `module_id`, `file_url`, `file_type`, `original_filename`, `uploaded_at`) VALUES
(1, 1, 'static/uploads/modules\\4a4633a5856e44ed8179f05068fbfbed.pdf', 'pdf', 'invoice_GFNqpDBLCvFbaYoAbCyF.pdf', '2025-06-26 18:34:41'),
(2, 1, 'static/uploads/modules\\72f7c8dc641f4cb6a32fa20aa7d0b767.docx', 'docx', 'Final_Exam_PHYS30010_-_Copy.docx', '2025-06-26 18:34:41'),
(3, 4, 'static/uploads/modules\\e50072b1a9ff4ed0be8132b8ab811eed.pdf', 'pdf', 'invoice_GFNqpDBLCvFbaYoAbCyF.pdf', '2025-06-26 19:06:24'),
(4, 4, 'static/uploads/modules\\43b01e8bd9344d06befa08b5a42f5d18.png', 'png', '62161cf7328ad280841f653f_esignature-signature.png', '2025-06-26 19:06:24'),
(5, 4, 'static/uploads/modules\\f78449483c094bfd82f16f5e90446504.pdf', 'pdf', 'invoice_GFNqpDBLCvFbaYoAbCyF.pdf', '2025-06-26 19:06:44'),
(6, 2, 'static/uploads/modules\\f049dbfec2e8403eaf2f428ac1083b76.png', 'png', 'poster.png', '2025-06-29 14:39:31'),
(7, 5, 'static/uploads/modules\\681108bac5cb493e8c4df5142192aea6.png', 'png', 'poster.png', '2025-07-03 18:56:58'),
(8, 7, 'static/uploads/modules\\d4ce3021c1f24f7f99dbd8e7bd7ff0a6.pdf', 'pdf', '4a4633a5856e44ed8179f05068fbfbed.pdf', '2025-07-05 18:42:58');

-- --------------------------------------------------------

--
-- Table structure for table `students`
--

CREATE TABLE `students` (
  `id` int(11) NOT NULL,
  `uid` varchar(128) NOT NULL,
  `email` varchar(255) NOT NULL,
  `name` varchar(255) DEFAULT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

--
-- Dumping data for table `students`
--

INSERT INTO `students` (`id`, `uid`, `email`, `name`) VALUES
(1, '', 'alice@example.com', 'Alice Brown'),
(2, '', 'bob@example.com', 'Bob Smith'),
(3, '', 'carol@example.com', 'Carol Jones'),
(4, '', 'aditariq111@gmail.com', 'Adil Tariq'),
(6, '', 'student@nexuno.com', 'Student'),
(7, 'wd3ClcYZzKRQiwzgj8xhbz1vHEs1', 'dhruvakaluvakolanu7@gmail.com', 'Dhruva Kaluvakolanu');

-- --------------------------------------------------------

--
-- Table structure for table `submissions`
--

CREATE TABLE `submissions` (
  `id` int(11) NOT NULL,
  `assignment_id` int(11) NOT NULL,
  `student_email` varchar(255) NOT NULL,
  `file_url` text DEFAULT NULL,
  `submitted_at` datetime DEFAULT current_timestamp(),
  `grade` varchar(10) DEFAULT NULL,
  `feedback` text DEFAULT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

-- --------------------------------------------------------

--
-- Table structure for table `weekly_content`
--

CREATE TABLE `weekly_content` (
  `id` int(11) NOT NULL,
  `course_id` int(11) NOT NULL,
  `week_number` int(11) NOT NULL,
  `topic_summary` text DEFAULT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

--
-- Indexes for dumped tables
--

--
-- Indexes for table `assignments`
--
ALTER TABLE `assignments`
  ADD PRIMARY KEY (`id`),
  ADD KEY `course_id` (`course_id`);

--
-- Indexes for table `assignment_files`
--
ALTER TABLE `assignment_files`
  ADD PRIMARY KEY (`id`),
  ADD KEY `assignment_id` (`assignment_id`);

--
-- Indexes for table `classes`
--
ALTER TABLE `classes`
  ADD PRIMARY KEY (`id`),
  ADD KEY `course_id` (`course_id`);

--
-- Indexes for table `courses`
--
ALTER TABLE `courses`
  ADD PRIMARY KEY (`id`);

--
-- Indexes for table `course_enrollments`
--
ALTER TABLE `course_enrollments`
  ADD PRIMARY KEY (`id`),
  ADD KEY `course_id` (`course_id`);

--
-- Indexes for table `discussion_posts`
--
ALTER TABLE `discussion_posts`
  ADD PRIMARY KEY (`id`),
  ADD KEY `course_id` (`course_id`);

--
-- Indexes for table `modules`
--
ALTER TABLE `modules`
  ADD PRIMARY KEY (`id`),
  ADD KEY `course_id` (`course_id`);

--
-- Indexes for table `module_files`
--
ALTER TABLE `module_files`
  ADD PRIMARY KEY (`id`),
  ADD KEY `module_id` (`module_id`);

--
-- Indexes for table `students`
--
ALTER TABLE `students`
  ADD PRIMARY KEY (`id`),
  ADD UNIQUE KEY `email` (`email`);

--
-- Indexes for table `submissions`
--
ALTER TABLE `submissions`
  ADD PRIMARY KEY (`id`),
  ADD KEY `assignment_id` (`assignment_id`);

--
-- Indexes for table `weekly_content`
--
ALTER TABLE `weekly_content`
  ADD PRIMARY KEY (`id`),
  ADD KEY `course_id` (`course_id`);

--
-- AUTO_INCREMENT for dumped tables
--

--
-- AUTO_INCREMENT for table `assignments`
--
ALTER TABLE `assignments`
  MODIFY `id` int(11) NOT NULL AUTO_INCREMENT, AUTO_INCREMENT=7;

--
-- AUTO_INCREMENT for table `assignment_files`
--
ALTER TABLE `assignment_files`
  MODIFY `id` int(11) NOT NULL AUTO_INCREMENT, AUTO_INCREMENT=10;

--
-- AUTO_INCREMENT for table `classes`
--
ALTER TABLE `classes`
  MODIFY `id` int(11) NOT NULL AUTO_INCREMENT, AUTO_INCREMENT=2;

--
-- AUTO_INCREMENT for table `courses`
--
ALTER TABLE `courses`
  MODIFY `id` int(11) NOT NULL AUTO_INCREMENT, AUTO_INCREMENT=12;

--
-- AUTO_INCREMENT for table `course_enrollments`
--
ALTER TABLE `course_enrollments`
  MODIFY `id` int(11) NOT NULL AUTO_INCREMENT, AUTO_INCREMENT=14;

--
-- AUTO_INCREMENT for table `discussion_posts`
--
ALTER TABLE `discussion_posts`
  MODIFY `id` int(11) NOT NULL AUTO_INCREMENT;

--
-- AUTO_INCREMENT for table `modules`
--
ALTER TABLE `modules`
  MODIFY `id` int(11) NOT NULL AUTO_INCREMENT, AUTO_INCREMENT=8;

--
-- AUTO_INCREMENT for table `module_files`
--
ALTER TABLE `module_files`
  MODIFY `id` int(11) NOT NULL AUTO_INCREMENT, AUTO_INCREMENT=9;

--
-- AUTO_INCREMENT for table `students`
--
ALTER TABLE `students`
  MODIFY `id` int(11) NOT NULL AUTO_INCREMENT, AUTO_INCREMENT=11;

--
-- AUTO_INCREMENT for table `submissions`
--
ALTER TABLE `submissions`
  MODIFY `id` int(11) NOT NULL AUTO_INCREMENT;

--
-- AUTO_INCREMENT for table `weekly_content`
--
ALTER TABLE `weekly_content`
  MODIFY `id` int(11) NOT NULL AUTO_INCREMENT;

--
-- Constraints for dumped tables
--

--
-- Constraints for table `assignments`
--
ALTER TABLE `assignments`
  ADD CONSTRAINT `assignments_ibfk_1` FOREIGN KEY (`course_id`) REFERENCES `courses` (`id`) ON DELETE CASCADE;

--
-- Constraints for table `assignment_files`
--
ALTER TABLE `assignment_files`
  ADD CONSTRAINT `assignment_files_ibfk_1` FOREIGN KEY (`assignment_id`) REFERENCES `assignments` (`id`) ON DELETE CASCADE;

--
-- Constraints for table `classes`
--
ALTER TABLE `classes`
  ADD CONSTRAINT `classes_ibfk_1` FOREIGN KEY (`course_id`) REFERENCES `courses` (`id`) ON DELETE CASCADE;

--
-- Constraints for table `course_enrollments`
--
ALTER TABLE `course_enrollments`
  ADD CONSTRAINT `course_enrollments_ibfk_1` FOREIGN KEY (`course_id`) REFERENCES `courses` (`id`) ON DELETE CASCADE;

--
-- Constraints for table `discussion_posts`
--
ALTER TABLE `discussion_posts`
  ADD CONSTRAINT `discussion_posts_ibfk_1` FOREIGN KEY (`course_id`) REFERENCES `courses` (`id`) ON DELETE CASCADE;

--
-- Constraints for table `modules`
--
ALTER TABLE `modules`
  ADD CONSTRAINT `modules_ibfk_1` FOREIGN KEY (`course_id`) REFERENCES `courses` (`id`) ON DELETE CASCADE;

--
-- Constraints for table `module_files`
--
ALTER TABLE `module_files`
  ADD CONSTRAINT `module_files_ibfk_1` FOREIGN KEY (`module_id`) REFERENCES `modules` (`id`) ON DELETE CASCADE;

--
-- Constraints for table `submissions`
--
ALTER TABLE `submissions`
  ADD CONSTRAINT `submissions_ibfk_1` FOREIGN KEY (`assignment_id`) REFERENCES `assignments` (`id`) ON DELETE CASCADE;

--
-- Constraints for table `weekly_content`
--
ALTER TABLE `weekly_content`
  ADD CONSTRAINT `weekly_content_ibfk_1` FOREIGN KEY (`course_id`) REFERENCES `courses` (`id`) ON DELETE CASCADE;
COMMIT;

/*!40101 SET CHARACTER_SET_CLIENT=@OLD_CHARACTER_SET_CLIENT */;
/*!40101 SET CHARACTER_SET_RESULTS=@OLD_CHARACTER_SET_RESULTS */;
/*!40101 SET COLLATION_CONNECTION=@OLD_COLLATION_CONNECTION */;
